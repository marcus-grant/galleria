# test/services/test_derive.py
"""
Tests for single-rendition derivation.
Author: Marcus Grant
Created: 2026-08-27
License: AGPL-3.0-or-later
"""

from dataclasses import replace
import json
from pathlib import Path
import re
import struct

from b3c32 import verify_conformance
import pytest
from PIL import Image

from conftest import make_pic
from galleria.config.default import RENDITION_SPECS
from galleria.models.spec import Format, RenditionSpec
from galleria.models.rendition import Derivation, PicRenditions
from galleria.services.derive import (
    CollectionDeriveError,
    DeriveError,
    adopt_rendition,
    derive_absences,
    derive_collection,
    derive_rendition,
)
from galleria.services.manifest_reader import read_manifest


@pytest.fixture
def _mk_src():
    """Build a source image on disk, overriding size, color, and format."""

    def _make(
        directory: Path,
        size: tuple[int, int] = (800, 600),
        fmt: str = "JPEG",
    ) -> Path:
        path = directory / f"source.{'jpg' if fmt == 'JPEG' else fmt.lower()}"
        Image.new("RGB", size).save(path, fmt)
        return path

    return _make


class TestDeriveRendition:
    """Encoding a single rendition from a source image."""

    STEM = Path("derived")

    @pytest.mark.parametrize("fmt", [Format.JPEG, Format.PJPEG, Format.WEBP])
    def test_writes_spec_fmt_at_mapped_ext(self, fmt, tmp_path, _mk_src):
        """The written file carries the spec's extension and opens as its format."""
        spec, stem = RenditionSpec(fmt, 400, 85), self.STEM
        written = derive_rendition(_mk_src(tmp_path), tmp_path, stem, spec)
        assert written.name == f"derived.{fmt.extension}"
        with Image.open(written) as img:
            assert img.format == fmt.pil_name

    @pytest.mark.parametrize("size", [(800, 600), (600, 800)])
    def test_longest_edge_matches_the_spec_dimension(self, size, tmp_path, _mk_src):
        """A 4:3 or 3:4 source scales exactly to a dimension divisible by 12.
        120 shares factors of both edge ratios, so scaled
        dimensions are integers & ratio compares exactly."""
        src, max_edge = _mk_src(tmp_path, size=size), 120
        spec = RenditionSpec(Format.JPEG, max_edge, 85)
        written = derive_rendition(src, tmp_path, self.STEM, spec)
        with Image.open(written) as img:
            assert max(img.size) == max_edge
            assert size[0] / size[1] == img.size[0] / img.size[1]

    def test_non_image_source_raises_derive_error(self, tmp_path):
        """A file that exists but holds no image data raises DeriveError."""
        (src := tmp_path / "foobar.jpg").write_bytes(b"foobar")
        dest = tmp_path / "derived.jpg"
        spec = RenditionSpec(Format.JPEG, 6, 85)
        match = re.escape(f"cannot derive {dest} from {src} as jpeg")
        with pytest.raises(DeriveError, match=match) as exc:
            derive_rendition(src, tmp_path, self.STEM, spec)
        assert exc.value.src_path == src
        assert exc.value.dst_path == dest
        assert exc.value.spec == spec
        assert isinstance(exc.value.cause, OSError)

    def test_missing_source_raises_derive_error(self, tmp_path):
        """A source path with no file raises DeriveError."""
        src = tmp_path / "absent.jpg"
        spec = RenditionSpec(Format.JPEG, 6, 85)
        with pytest.raises(DeriveError) as exc:
            derive_rendition(src, tmp_path, self.STEM, spec)
        assert exc.value.src_path == src
        assert isinstance(exc.value.cause, OSError)

    def test_failed_encode_raises_derive_error(self, tmp_path, _mk_src, monkeypatch):
        """An encoder failure surfaces as DeriveError carrying the spec."""
        src = _mk_src(tmp_path)
        spec = RenditionSpec(Format.WEBP, 120, 85)

        def _boom(*args, **kwargs):
            _, _ = args, kwargs  # Shut up LSP
            raise OSError("encoder refused")

        monkeypatch.setattr(Image.Image, "save", _boom)
        with pytest.raises(DeriveError) as exc:
            derive_rendition(src, tmp_path, self.STEM, spec)
        assert exc.value.spec == spec
        assert isinstance(exc.value.cause, OSError)


def _derived(src: Path, fmt: Format = Format.WEBP, dim: int = 40) -> Image.Image:
    """Derive src and return the written image, loaded."""
    spec = RenditionSpec(fmt, dim, 90)
    path = derive_rendition(src, src.parent / "out", Path("derived"), spec)
    with Image.open(path) as img:
        img.load()
        return img


def _near(pixel, expected: tuple[int, ...], tolerance: int = 12) -> bool:
    """Whether every channel is within what lossy encoding can move it."""
    assert len(pixel) == len(expected), f"{pixel} against {expected}"
    return all(abs(p - e) <= tolerance for p, e in zip(pixel, expected))


ORIENTATION = 0x0112  # The EXIF tag

COLORS = {
    "R": (255, 0, 0),
    "G": (0, 255, 0),
    "B": (0, 0, 255),
    "Y": (255, 255, 0),
}


def _corners() -> Image.Image:
    """An 80x40 image: red and green above, blue and yellow below."""
    img = Image.new("RGB", (80, 40))
    for letter, spot in zip("RGBY", [(0, 0), (40, 0), (0, 20), (40, 20)]):
        img.paste(COLORS[letter], (*spot, spot[0] + 40, spot[1] + 20))
    return img


def _landed(img: Image.Image) -> str:
    """The corner colors as letters: top left, top right, then the bottom."""
    right, bottom = img.width - 4, img.height - 4
    found = ""
    for spot in [(3, 3), (right, 3), (3, bottom), (right, bottom)]:
        found += next(k for k, c in COLORS.items() if _near(img.getpixel(spot), c))
    return found


def _exif_with_bad_maker(orientation: int) -> bytes:
    """EXIF holding an orientation beside a Make tag typed as a float.

    Pillow reads the orientation from it but cannot write it back.
    """
    make = struct.pack("<HHIf", 0x010F, 11, 1, 1.0)
    turn = struct.pack("<HHII", ORIENTATION, 3, 1, orientation)
    ifd = struct.pack("<H", 2) + make + turn + bytes(4)
    return b"Exif\0\0II*\0" + struct.pack("<I", 8) + ifd


class TestOrientation:
    """Derived images come out upright, once."""

    # Where the corners belong for each value, worked out by hand from
    # the EXIF definition of the stored row 0 and column 0.
    UPRIGHT = {
        1: "RGBY",
        2: "GRYB",
        3: "YBGR",
        4: "BYRG",
        5: "RBGY",
        6: "BRYG",
        7: "YGBR",
        8: "GYRB",
    }

    def _src(self, directory: Path, exif: bytes | None) -> Path:
        """Save the corner image as a JPEG with the given EXIF.

        It records a resolution. Without one, Pillow looks for it in the
        EXIF while opening the file and hides any error it meets there.
        """
        path = directory / "source.jpg"
        _corners().save(path, quality=95, dpi=(72, 72), exif=exif or b"")
        return path

    def _exif(self, orientation: int) -> bytes:
        """EXIF holding only an orientation."""
        (exif := Image.Exif())[ORIENTATION] = orientation
        return exif.tobytes()

    @pytest.mark.parametrize("value", UPRIGHT)
    def test_applies_every_orientation(self, value, tmp_path):
        """Each value moves the corners and the dimensions as EXIF defines."""
        img = _derived(self._src(tmp_path, self._exif(value)))
        assert _landed(img) == self.UPRIGHT[value]
        assert img.size == ((40, 20) if value < 5 else (20, 40))

    def test_rotates_despite_another_damaged_tag(self, tmp_path):
        """A readable orientation counts even if the EXIF cannot be rewritten."""
        img = _derived(self._src(tmp_path, _exif_with_bad_maker(6)))
        assert _landed(img) == self.UPRIGHT[6]

    @pytest.mark.parametrize("value", [None, 0, 9])
    def test_missing_or_invalid_value_leaves_the_image(self, value, tmp_path):
        """No tag, or a value EXIF does not define, rotates nothing."""
        exif = None if value is None else self._exif(value)
        img = _derived(self._src(tmp_path, exif))
        assert _landed(img) == "RGBY"
        assert img.size == (40, 20)

    @pytest.mark.parametrize("fmt", list(Format))
    def test_output_carries_no_orientation(self, fmt, tmp_path):
        """A viewer has no tag left to rotate the output by again."""
        img = _derived(self._src(tmp_path, self._exif(6)), fmt)
        assert ORIENTATION not in img.getexif()

    @pytest.mark.parametrize(
        "exif",
        [b"Exif\0\0not a tiff header", b"Exif\0\0II*\0"],
        ids=["bad header", "truncated"],
    )
    def test_unreadable_exif_still_derives(self, exif, tmp_path):
        """EXIF that Pillow raises on costs the rotation, not the photo."""
        src = self._src(tmp_path, exif)
        with Image.open(src) as img, pytest.raises((SyntaxError, struct.error)):
            img.getexif()
        assert _landed(_derived(src)) == "RGBY"

    def test_small_tiff_is_rotated_once(self, tmp_path):
        """Pillow rotates a TIFF as it loads, so derive must not repeat it.
        The source is within the size limit, so no resize loads it first."""
        (exif := Image.Exif())[ORIENTATION] = 6
        _corners().save(src := tmp_path / "source.tif", exif=exif)
        img = _derived(src, dim=100)
        assert _landed(img) == self.UPRIGHT[6]
        assert img.size == (40, 80)


def _halves(mode: str, left, right) -> Image.Image:
    """An 80x40 image of two flat halves."""
    img = Image.new(mode, (80, 40), left)
    img.paste(right, (40, 0, 80, 40))
    return img


def _save_png(directory: Path, img: Image.Image, **options) -> Path:
    """Save img as the PNG source of a derive."""
    img.save(path := directory / "source.png", **options)
    return path


RED, BLUE, WHITE = (255, 0, 0), (0, 0, 255), (255, 255, 255)
GRAY_16 = 30000  # A mid gray of 16 bits, 117 of 8


class TestTransparency:
    """Every kind of source derives, transparent or not."""

    # The colors of the left and right halves. None is transparent.
    SOURCES = {
        "rgba": (None, BLUE),
        "gray alpha": (None, (90, 90, 90)),
        "palette": (RED, BLUE),
        "clear palette": (None, BLUE),
        "color key": (None, BLUE),
        "gray key": (None, (90, 90, 90)),
        "gray 16 bit": ((117, 117, 117), (117, 117, 117)),
        "keyed 16 bit": ((117, 117, 117), (117, 117, 117)),  # The key is ignored
    }

    def _src(self, directory: Path, kind: str) -> Path:
        """Save a source PNG of one of the SOURCES kinds."""
        options = {}
        match kind:
            case "rgba":
                img = _halves("RGBA", (*RED, 0), (*BLUE, 255))
            case "gray alpha":
                img = _halves("LA", (0, 0), (90, 255))
            case "palette":
                img = _halves("RGB", RED, BLUE).quantize(4)
            case "clear palette":
                img = _halves("RGB", RED, BLUE).quantize(4)
                options["transparency"] = img.getpixel((0, 0))
            case "color key":
                img = _halves("RGB", RED, BLUE)
                options["transparency"] = RED
            case "gray key":
                img = _halves("L", 10, 90)
                options["transparency"] = 10
            case "keyed 16 bit":
                img = Image.new("I;16", (80, 40), GRAY_16)
                options["transparency"] = GRAY_16
            case _:
                img = Image.new("I;16", (80, 40), GRAY_16)
        return _save_png(directory, img, **options)

    @pytest.mark.parametrize("fmt", [Format.JPEG, Format.PJPEG])
    @pytest.mark.parametrize("kind", SOURCES)
    def test_jpeg_puts_transparent_areas_on_white(self, kind, fmt, tmp_path):
        """JPEG has no transparency, so what is clear becomes white."""
        img = _derived(self._src(tmp_path, kind), fmt).convert("RGB")
        left, right = self.SOURCES[kind]
        assert _near(img.getpixel((5, 10)), left or WHITE)
        assert _near(img.getpixel((35, 10)), right)

    @pytest.mark.parametrize("kind", SOURCES)
    def test_webp_keeps_transparent_areas(self, kind, tmp_path):
        """What is clear stays clear, and everything else is opaque."""
        img = _derived(self._src(tmp_path, kind)).convert("RGBA")
        left, right = self.SOURCES[kind]
        if left is None:
            assert img.getchannel("A").getpixel((5, 10)) == 0
        else:
            assert _near(img.getpixel((5, 10)), (*left, 255))
        assert _near(img.getpixel((35, 10)), (*right, 255))

    def test_partly_transparent_areas_blend_into_white(self, tmp_path):
        """Half-clear red on white is pink, not red and not white."""
        img = Image.new("RGBA", (80, 40), (*RED, 128))
        out = _derived(_save_png(tmp_path, img), Format.JPEG)
        assert _near(out.getpixel((5, 10)), (255, 127, 127))

    @pytest.mark.parametrize("fmt", list(Format))
    def test_palette_images_shrink_smoothly(self, fmt, tmp_path):
        """One-pixel black and white stripes average to gray at half size."""
        img = Image.new("RGB", (80, 40), WHITE)
        for x in range(0, 80, 2):
            img.paste((0, 0, 0), (x, 0, x + 1, 40))
        src = _save_png(tmp_path, img.quantize(2))
        out = _derived(src, fmt).convert("L")
        assert _near((out.getpixel((20, 10)),), (127,), tolerance=20)


class _Recorder:
    """A stand-in generator that writes a stub file and records its calls."""

    def __init__(self) -> None:
        self.calls: list[tuple[Path, Path, Path, RenditionSpec]] = []

    def __call__(
        self, src_path: Path, dest_dir: Path, stem: Path, spec: RenditionSpec
    ) -> Path:
        """Write a stub file, record the call, return the path written."""
        self.calls.append((src_path, dest_dir, stem, spec))
        path = dest_dir / f"{stem}.{spec.format.extension}"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"stub")
        return path


class TestDeriveAbsences:
    """Filling a sparse record from its shallowest present rendition."""

    def test_derives_every_deeper_absence(self, tmp_path, _mk_src):
        """Each absence deeper than the source is generated from it."""
        specs = {
            d: RenditionSpec(Format.WEBP, 120, 85)
            for d in (Derivation.DISPLAY, Derivation.PREVIEW, Derivation.THUMB)
        }
        src = _mk_src(tmp_path)
        rends = PicRenditions(Path("2026/a"), original=make_pic())
        filled = derive_absences(rends, specs, src, tmp_path, (gen := _Recorder()))
        assert [s for _, _, _, s in gen.calls] == list(specs.values())
        assert filled.absent == []

    def test_aliases_shallower_and_derives_deeper(self, tmp_path, _mk_src):
        """Shallower absences alias the source; deeper ones derive from it."""
        src = _mk_src(tmp_path)
        display = make_pic()
        rends = PicRenditions(Path("2026/a"), display=display)
        specs = {
            d: RenditionSpec(Format.WEBP, 120, 85)
            for d in (Derivation.ORIGINAL, Derivation.PREVIEW, Derivation.THUMB)
        }
        filled = derive_absences(rends, specs, src, tmp_path, (gen := _Recorder()))
        assert filled.original is filled.display
        assert filled.preview is not display
        assert filled.thumb is not display
        expect = [tmp_path / "preview", tmp_path / "thumb"]
        assert [d for _, d, _, _ in gen.calls] == expect
        assert filled.absent == []
        assert all(s == src for s, _, _, _ in gen.calls)

    def test_aliases_every_shallower_absence(self, tmp_path, _mk_src):
        """A thumb-only record aliases all three shallower absences."""
        src = _mk_src(tmp_path)
        thumb = make_pic()
        rends = PicRenditions(Path("2026/a"), thumb=thumb)
        filled = derive_absences(rends, {}, src, tmp_path, (gen := _Recorder()))
        assert all(p is filled.thumb for _, p in filled.present)
        assert gen.calls == []

    def test_a_full_record_generates_nothing(self, tmp_path, _mk_src):
        """A record with no absences returns unchanged without generating."""
        src = _mk_src(tmp_path)
        pics = {d.name.lower(): make_pic() for d in Derivation}
        rends = PicRenditions(Path("2026/a"), **pics)
        filled = derive_absences(rends, {}, src, tmp_path, (gen := _Recorder()))
        assert gen.calls == []
        for deriv, pic in filled.present:
            given = getattr(rends, deriv.name.lower())
            prefixed = Path(deriv.name.lower()) / given.relative_path
            assert pic == replace(given, relative_path=prefixed)

    def test_every_returned_path_starts_with_its_kind(self, tmp_path, _mk_src):
        """Filled paths are pics-dir-relative and prefixed by kind, aliases too."""
        display = make_pic(relative_path=Path(rel := "2026/a.jpg"))
        rends = PicRenditions(Path("2026/a"), display=display)
        specs = {
            d: RenditionSpec(Format.WEBP, 120, 85)
            for d in (Derivation.PREVIEW, Derivation.THUMB)
        }
        filled = derive_absences(rends, specs, _mk_src(tmp_path), tmp_path, _Recorder())
        assert filled.display is not None and filled.original is not None
        assert filled.display.relative_path == Path("display") / rel
        assert filled.original.relative_path == filled.display.relative_path
        for deriv, pic in filled.present:
            if deriv > Derivation.DISPLAY:
                assert pic.relative_path.parts[0] == deriv.name.lower()


def _write_collection(
    manifest_path: Path,
    root: Path,
    names: list[Path],
    size: tuple[int, int] = (800, 600),
) -> Path:
    """Write a manifest and the real images it names under root.

    Duplicated from test/command/test_derive.py deliberately: the
    clean conftest version demands the derive-pipeline or orphan
    removal scope. Centralize or replace when NormPic ships a
    consumer package with test factories.
    DELETEME once appropriate PR centralizes this helper which is duped
    """
    root.mkdir(parents=True, exist_ok=True)
    for n in names:
        path = root / n
        path.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", size).save(path, "JPEG")
    manifest = {
        "version": "0.1.0",
        "collection_name": "wedding",
        "generated_at": "2026-08-17T09:00:00Z",
        "collection_root": str(root),
        "pic": [
            {
                "hash": "b3c32:NW9MKEFNZ6GTD8209QN3DQ69",
                "relative_path": str(n),
                "size_bytes": 1024,
                "mtime": "2026-08-17T08:00:00Z",
            }
            for n in names
        ],
    }
    manifest_path.write_text(json.dumps(manifest))
    return manifest_path


class TestDeriveCollection:
    """derive_collection fills merged records and aggregates failures."""

    def test_fills_every_record_in_merge_order(self, tmp_path):
        """A clean collection returns one filled record per photo, in order."""
        names = [Path("a.jpg"), Path("b.jpg")]
        manifest = _write_collection(tmp_path / "m.json", tmp_path / "src", names)
        records = derive_collection(
            manifest_o=read_manifest(manifest),
            manifest_d=None,
            specs=RENDITION_SPECS,
            output_dir=tmp_path / "_build",
        )
        assert [r.key for r in records] == [Path("a"), Path("b")]
        assert all(r.absent == [] for r in records)

    def test_derive_error_fails_that_record_and_continues(self, tmp_path):
        """A DeriveError on one record does not stop the others filling."""
        names = [Path("a.jpg"), Path("b.jpg")]
        manifest = _write_collection(tmp_path / "m.json", tmp_path / "src", names)
        (tmp_path / "src" / "a.jpg").write_text("not an image")
        with pytest.raises(CollectionDeriveError) as e:
            derive_collection(
                manifest_o=read_manifest(manifest),
                manifest_d=None,
                specs=RENDITION_SPECS,
                output_dir=tmp_path / "_build",
            )
        assert [r.key for r in e.value.records] == [Path("b")]
        assert all(r.absent == [] for r in e.value.records)

    def test_failures_raise_after_the_loop_with_partials(self, tmp_path):
        """CollectionDeriveError carries failures and the records that filled."""
        names = [Path("a.jpg"), Path("b.jpg")]
        manifest = _write_collection(tmp_path / "m.json", tmp_path / "src", names)
        (tmp_path / "src" / "a.jpg").write_text("not an image")
        with pytest.raises(CollectionDeriveError) as e:
            derive_collection(
                manifest_o=read_manifest(manifest),
                manifest_d=None,
                specs=RENDITION_SPECS,
                output_dir=tmp_path / "_build",
            )
        assert len(e.value.failures) == 1
        assert "a.jpg" in e.value.failures[0]
        assert len(e.value.records) == 1

    def test_empty_manifests_fill_nothing_and_raise_nothing(self):
        """Two absent manifests produce an empty record list."""
        records = derive_collection(
            manifest_o=None,
            manifest_d=None,
            specs=RENDITION_SPECS,
            output_dir=Path("unused"),
        )
        assert records == []


class TestAdoptRendition:
    """adopt_rendition predicts paths and never encodes."""

    def test_returns_the_path_derive_would_write(self, tmp_path, _mk_src):
        """Adoption after a real derive returns the identical path."""
        src, dst = _mk_src(tmp_path), tmp_path / "out"
        spec = RENDITION_SPECS[Derivation.THUMB]
        written = derive_rendition(src, dst, Path("derived"), spec)
        adopted = adopt_rendition(src, dst, Path("derived"), spec)
        assert adopted == written

    def test_missing_file_raises_derive_error(self, tmp_path):
        """A rendition absent on disk raises, naming the expected path."""
        spec = RENDITION_SPECS[Derivation.THUMB]
        src, dst = tmp_path / "src.jpg", tmp_path / "dst"
        with pytest.raises(DeriveError, match="derived.webp"):
            adopt_rendition(src, dst, Path("derived"), spec)

    def test_adopting_reads_real_file_metadata(self, tmp_path, _mk_src):
        """derive_collection with adopt fills Pics from the on-disk files."""
        names = [Path("a.jpg")]
        manifest = _write_collection(tmp_path / "m.json", tmp_path / "src", names)
        manifest_o = read_manifest(manifest)
        args = (manifest_o, None, RENDITION_SPECS, tmp_path / "_build")
        derived = derive_collection(*args)
        adopted = derive_collection(*args, generate=adopt_rendition)
        assert adopted == derived


class TestB3C32:
    """Pin library to its own conformance standard"""

    def test_b3c32_still_honors_its_contract(self):
        """The pinned b3c32 conforms; a bump breaking the surface fails here."""
        verify_conformance()
