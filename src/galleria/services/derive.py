# src/galleria/services/derive.py
"""
Derivation of renditions from a source image.
Author: Marcus Grant
Created: 2026-08-27
Revised: 2026-12-30
License: AGPL-3.0-or-later
"""

from dataclasses import replace
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from typing import Callable

from b3c32 import hash_b32
from PIL import ExifTags, ImageCms
from PIL import Image as Img

from galleria.models.normpic import NormpicManifest, Pic
from galleria.models.rendition import Derivation, PicRenditions
from galleria.models.spec import RenditionSpec
from galleria.services.rendition import merge_variants


class DeriveError(Exception):
    """A rendition that could not be encoded."""

    def __init__(
        self, src_path: Path, dst_path: Path, spec: RenditionSpec, cause: Exception
    ) -> None:
        """Record what failed to encode and why."""
        self.src_path = src_path
        self.dst_path = dst_path
        self.spec = spec
        self.cause = cause
        msg = f"cannot derive {dst_path} from {src_path} "
        super().__init__(msg + f"as {spec.format.value}: {cause}")


# What turns the pixels upright for each EXIF orientation; 1 already is.
_UPRIGHT_BY = {
    2: Img.Transpose.FLIP_LEFT_RIGHT,
    3: Img.Transpose.ROTATE_180,
    4: Img.Transpose.FLIP_TOP_BOTTOM,
    5: Img.Transpose.TRANSPOSE,
    6: Img.Transpose.ROTATE_270,
    7: Img.Transpose.TRANSVERSE,
    8: Img.Transpose.ROTATE_90,
}


def _upright(img: Img.Image) -> Img.Image:
    """Return img rotated as its EXIF orientation says, if it has a valid one.

    ImageOps.exif_transpose is not used because it also rewrites the
    EXIF, which fails on some damaged data that still has a readable
    orientation.
    """
    img.load()  # Pillow rotates a TIFF here and then drops its orientation
    try:
        method = _UPRIGHT_BY.get(img.getexif().get(ExifTags.Base.Orientation, 1))
    except Exception:  # Damaged EXIF raises many types, none worth the photo
        return img
    return img if method is None else img.transpose(method)


def _working_mode(img: Img.Image) -> Img.Image:
    """Return img in a mode that resizes smoothly and keeps its transparency.

    Must run before the resize: Pillow resizes palette images without
    smoothing, and smoothing would blur a transparent color key into
    colors that no longer match it. 16-bit grayscale is scaled to 8
    bits, because converting it directly clips it to white; a color key
    in it is ignored. Other modes come back as they are.
    """
    if img.mode.startswith("I;16"):
        img.info.pop("transparency", None)
        return img.convert("I").point(lambda v: v * (1 / 257) + 0.5).convert("L")
    if img.mode in ("P", "PA"):
        return img.convert("RGBA" if img.has_transparency_data else "RGB")
    if img.mode in ("RGB", "L") and img.has_transparency_data:
        return img.convert({"RGB": "RGBA", "L": "LA"}[img.mode])
    return img


# The color space a profile must describe to fit an image of each mode.
_PROFILE_SPACE = {
    "RGB": "RGB ",
    "RGBA": "RGB ",
    "L": "GRAY",
    "LA": "GRAY",
    "CMYK": "CMYK",
}


def _usable_profile(mode: str, icc: bytes | None) -> ImageCms.ImageCmsProfile | None:
    """Return icc opened, or None if it is unreadable or does not fit mode."""
    if not icc:
        return None
    try:
        profile = ImageCms.ImageCmsProfile(BytesIO(icc))
    except (OSError, ImageCms.PyCMSError):
        return None
    # getattr, because Pillow annotates this attribute as the file it was read from
    space = getattr(profile.profile, "xcolor_space", None)
    return profile if space and space == _PROFILE_SPACE.get(mode) else None


def _to_srgb(img: Img.Image, profile: ImageCms.ImageCmsProfile) -> Img.Image:
    """Return img converted from profile to sRGB, keeping any alpha."""
    alpha = img.getchannel("A") if img.mode == "LA" else None
    ink = img if alpha is None else img.getchannel("L")
    srgb = ImageCms.createProfile("sRGB")
    out = ImageCms.profileToProfile(ink, profile, srgb, outputMode="RGB")
    assert out is not None, "only an in-place conversion returns None"
    if alpha is not None:
        out.putalpha(alpha)
    return out


def _with_color(img: Img.Image, icc: bytes | None) -> tuple[Img.Image, bytes]:
    """Return img ready to encode, and the profile to write or empty bytes.

    An RGB image keeps its pixels and its profile. Grayscale and CMYK
    with a profile are converted to sRGB instead, because their profile
    does not fit an RGB file. CMYK never stays CMYK. A profile that
    cannot be used is dropped.
    """
    profile = _usable_profile(img.mode, icc)
    if profile is not None and icc is not None:
        if img.mode in ("RGB", "RGBA"):
            return img, icc
        try:
            return _to_srgb(img, profile), b""
        except ImageCms.PyCMSError:  # Readable, but lacks what converting needs
            pass
    return (img.convert("RGB") if img.mode == "CMYK" else img), b""


def _on_white(img: Img.Image) -> Img.Image:
    """Return img with its transparent areas on white, and no alpha."""
    if img.mode not in ("RGBA", "LA"):
        return img
    white = Img.new("RGBA", img.size, "white")
    return Img.alpha_composite(white, img.convert("RGBA")).convert("RGB")


def derive_rendition(
    src_path: Path, dest_dir: Path, stem: Path, spec: RenditionSpec
) -> Path:
    """Encode src_path into dest_dir as stem plus the spec's extension.

    The image is written upright, without an orientation tag.
    Transparent areas stay transparent in WebP and become white in JPEG.
    An RGB source's color profile is copied into the output, and other
    sources with a profile are converted to sRGB.

    The output filename comes from the spec's format, so the written
    extension can never disagree with the encoded bytes. Any OSError
    from reading, resizing, or writing is re-raised as DeriveError
    carrying both paths, the spec, and the original cause.

    Returns the path written.
    """
    path = dest_dir / stem.with_suffix(f".{spec.format.extension}")
    path.parent.mkdir(parents=True, exist_ok=True)
    dim = spec.max_dimension
    try:
        with Img.open(src_path) as src:
            img = _working_mode(src)
            img.thumbnail((dim, dim), Img.Resampling.LANCZOS)
            img, icc = _with_color(_upright(img), src.info.get("icc_profile"))
            if spec.format.pil_name == "JPEG":
                img = _on_white(img)
            img.save(path, spec.format.pil_name, icc_profile=icc, **spec.pil_args)
    except OSError as e:  # Parent class to whole domain of derive error causes
        raise DeriveError(src_path, path, spec, cause=e)
    return path


def derive_absences(
    renditions: PicRenditions,
    specs: dict[Derivation, RenditionSpec],
    src_path: Path,
    dest_dir: Path,
    generate: Callable[[Path, Path, Path, RenditionSpec], Path] = derive_rendition,
) -> PicRenditions:
    """Fill a record's absences, deriving deeper ones and aliasing shallower ones.

    Every Pic in the returned record has a relative_path relative to
    dest_dir and starting with its kind directory. Manifested Pics are
    re-keyed under their kind; derived Pics are written there; an
    aliased shallower absence holds the deeper Pic itself and so
    carries that Pic's kind.
    """
    present = {
        d: replace(p, relative_path=Path(d.name.lower()) / p.relative_path)
        for d, p in renditions.present
    }
    origin_deriv = renditions.present[0][0]
    origin_pic = present[origin_deriv]
    derived_pics: dict[Derivation, Pic] = {}
    for deriv in renditions.absent:
        if deriv < origin_deriv:
            derived_pics[deriv] = origin_pic
            continue
        deriv_dest_dir = dest_dir / deriv.name.lower()
        path = generate(src_path, deriv_dest_dir, renditions.key, specs[deriv])
        stat = path.stat()
        derived_pics[deriv] = Pic(
            hash=f"b3c32:{hash_b32(path.read_bytes(), 120)}",
            relative_path=path.relative_to(dest_dir),
            size_bytes=stat.st_size,
            mtime=datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc),
        )
    fields = {d.name.lower(): p for d, p in present.items()}
    fields.update({d.name.lower(): p for d, p in derived_pics.items()})
    return PicRenditions(renditions.key, **fields)


def adopt_rendition(
    src_path: Path, dest_dir: Path, stem: Path, spec: RenditionSpec
) -> Path:
    """Return the path derive_rendition would write, without encoding.

    Path prediction only: the extension comes from the spec and the
    directory from the caller, the same inputs derive_rendition uses,
    so the two can never disagree. The file must already exist from a
    prior derive run; a missing file raises DeriveError so the edge
    can stop and tell the user to re-run derive. src_path is unused,
    accepted to match the generate signature.
    """
    path = dest_dir / stem.with_suffix(f".{spec.format.extension}")
    if not path.is_file():
        msg = "not derived; re-run derive"
        raise DeriveError(src_path, path, spec, cause=FileNotFoundError(msg))
    return path


class CollectionDeriveError(Exception):
    """Raised after a collection fill when any record failed.

    Carries the failure messages and the records that did fill, so an
    edge can choose to continue with the partial result or stop.
    """

    def __init__(self, failures: list[str], records: list[PicRenditions]) -> None:
        """Record what failed and what still filled."""
        self.failures = failures
        self.records = records
        super().__init__(f"{len(failures)} records failed to fill")


def derive_collection(
    manifest_o: NormpicManifest | None,
    manifest_d: NormpicManifest | None,
    specs: dict[Derivation, RenditionSpec],
    output_dir: Path,
    generate: Callable[[Path, Path, Path, RenditionSpec], Path] = derive_rendition,
) -> list[PicRenditions]:
    """Fill every record of a merged collection, returning the filled records.

    Merges the variant manifests, resolves each record's source from
    its shallowest present rendition, and fills its absences through
    generate. A record whose source has no manifest root, or whose
    generation raises DeriveError, is recorded as a failure; the loop
    finishes the collection, then raises CollectionDeriveError carrying
    the failures and the records that filled.

    Returns the filled records in merge order when nothing failed.
    """
    roots = {
        Derivation.ORIGINAL: manifest_o.collection_root if manifest_o else None,
        Derivation.DISPLAY: manifest_d.collection_root if manifest_d else None,
    }
    manifest = manifest_o or manifest_d
    name = manifest.collection_name if manifest else ""
    dest_dir = output_dir / "pics" / name
    records: list[PicRenditions] = []
    failures: list[str] = []
    for r in merge_variants(manifest_o, manifest_d):
        src_deriv, src_pic = r.present[0]
        root = roots[src_deriv]
        assert root is not None, "Unknown Error: This codepath shouldn't be possible"
        src_path = root / src_pic.relative_path
        try:
            records.append(derive_absences(r, specs, src_path, dest_dir, generate))
        except DeriveError as e:
            failures.append(str(e))
    if failures:
        raise CollectionDeriveError(failures, records)
    return records
