from contextlib import closing
from hashlib import sha256
import logging
from pathlib import Path
from tempfile import NamedTemporaryFile
from xml.etree import ElementTree
from zipfile import BadZipFile, ZipFile

from fastapi import APIRouter, Depends, HTTPException, UploadFile
from fastapi.responses import FileResponse

from database import connect
from sessions import check_write, current_account


router = APIRouter(tags=["attachments"])
logger = logging.getLogger(__name__)
UPLOAD_DIR = Path(__file__).with_name("uploads")
LIMIT = 25 * 1024 * 1024
TYPES = {
    ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".mp4": "video/mp4",
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
}


def valid_file(path, suffix):
    with path.open("rb") as file:
        head = file.read(16)
    if suffix in (".jpg", ".jpeg"):
        return head.startswith(bytes.fromhex("ffd8ff"))
    if suffix == ".png":
        return head.startswith(bytes.fromhex("89504e470d0a1a0a"))
    if suffix == ".mp4":
        return head[4:8] == b"ftyp"
    if suffix == ".pdf":
        return head.startswith(b"%PDF-")
    try:
        with ZipFile(path) as archive:
            names = archive.namelist()
            member = "word/document.xml" if suffix == ".docx" else "ppt/presentation.xml"
            return "[Content_Types].xml" in names and member in names
    except BadZipFile:
        return False


def remove_file(path):
    try:
        (UPLOAD_DIR / path).unlink(missing_ok=True)
    except OSError:
        logger.warning("Could not remove an upload from local storage.")


@router.post("/posts/{post_id}/attachments", dependencies=[Depends(check_write)])
def upload_file(post_id: int, file: UploadFile, account: int = Depends(current_account)):
    with closing(connect()) as db:
        post = db.execute("SELECT status FROM posts WHERE id = ? AND linkedin_account_id = ?",
                          (post_id, account)).fetchone()
    if not post:
        raise HTTPException(404, "Post not found.")
    if post["status"] != "draft":
        raise HTTPException(409, "Attachments can be changed while the post is a draft.")

    name = (file.filename or "").replace("\\", "/").split("/")[-1][:200]
    suffix = Path(name).suffix.lower()
    if suffix not in TYPES:
        raise HTTPException(415, "Choose a JPG, PNG, MP4, PDF, DOCX, or PPTX file.")

    size = 0
    digest = sha256()
    temp = None
    try:
        UPLOAD_DIR.mkdir(exist_ok=True)
        with NamedTemporaryFile(dir=UPLOAD_DIR, delete=False) as target:
            temp = Path(target.name)
            while chunk := file.file.read(65536):
                size += len(chunk)
                if size > LIMIT:
                    raise HTTPException(413, "Each file must be 25 MB or smaller.")
                digest.update(chunk)
                target.write(chunk)
        if not size or not valid_file(temp, suffix):
            raise HTTPException(415, "The file contents do not match its extension.")
        path = f"{post_id}-{digest.hexdigest()}{suffix}"
        with closing(connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            post = db.execute("SELECT status FROM posts WHERE id = ? AND linkedin_account_id = ?",
                              (post_id, account)).fetchone()
            if not post or post["status"] != "draft":
                raise HTTPException(409, "The draft is no longer editable.")
            existing = db.execute("SELECT id FROM attachments WHERE path = ?", (path,)).fetchone()
            if existing:
                return {"id": existing["id"]}
            count = db.execute("SELECT COUNT(*) FROM attachments WHERE post_id = ?", (post_id,)).fetchone()[0]
            if count >= 10:
                raise HTTPException(422, "A post can contain up to 10 files.")
            temp.replace(UPLOAD_DIR / path)
            row = db.execute("INSERT INTO attachments(post_id, name, path, media_type, size) VALUES (?, ?, ?, ?, ?)",
                             (post_id, name, path, TYPES[suffix], size))
            return {"id": row.lastrowid}
    except OSError:
        raise HTTPException(507, "The server could not store the file.") from None
    finally:
        if temp:
            remove_file(temp.name)


def find_file(file_id, account):
    with closing(connect()) as db:
        file = db.execute("""
            SELECT a.* FROM attachments a JOIN posts p ON p.id = a.post_id
            WHERE a.id = ? AND p.linkedin_account_id = ?
        """, (file_id, account)).fetchone()
    if not file or not (UPLOAD_DIR / file["path"]).is_file():
        raise HTTPException(404, "Attachment not found.")
    return file


@router.get("/attachments/{file_id}")
def view_file(file_id: int, account: int = Depends(current_account)):
    file = find_file(file_id, account)
    inline = file["media_type"].startswith(("image/", "video/")) or file["media_type"] == "application/pdf"
    return FileResponse(UPLOAD_DIR / file["path"], media_type=file["media_type"], filename=file["name"],
                        content_disposition_type="inline" if inline else "attachment",
                        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store",
                                 "Content-Security-Policy": "sandbox"})


@router.get("/attachments/{file_id}/preview")
def preview_document(file_id: int, account: int = Depends(current_account)):
    file = find_file(file_id, account)
    suffix = Path(file["path"]).suffix
    if suffix not in (".docx", ".pptx"):
        raise HTTPException(415, "A text preview is available for DOCX and PPTX files.")
    parts = []
    try:
        with ZipFile(UPLOAD_DIR / file["path"]) as archive:
            entries = set(archive.namelist())
            names = ["word/document.xml"] if suffix == ".docx" else [
                f"ppt/slides/slide{number}.xml" for number in range(1, 6)
                if f"ppt/slides/slide{number}.xml" in entries
            ]
            for name in names:
                with archive.open(name) as entry:
                    data = entry.read(256 * 1024 + 1)
                if len(data) > 256 * 1024 or b"<!DOCTYPE" in data or b"<!ENTITY" in data:
                    raise ValueError("Unsupported preview content.")
                root = ElementTree.fromstring(data)
                parts.extend(tag.text for tag in root.iter()
                             if tag.tag.endswith("}t") and tag.text)
    except (BadZipFile, ElementTree.ParseError, KeyError, OSError, ValueError, RuntimeError):
        raise HTTPException(422, "A text preview could not be generated for this file.") from None
    return {"text": " ".join(parts)[:3000]}


@router.delete("/attachments/{file_id}", dependencies=[Depends(check_write)])
def delete_file(file_id: int, account: int = Depends(current_account)):
    with closing(connect()) as db, db:
        row = db.execute("""
            DELETE FROM attachments WHERE id = ? AND post_id IN (
                SELECT id FROM posts WHERE linkedin_account_id = ? AND status = 'draft'
            ) RETURNING path
        """, (file_id, account)).fetchone()
    if not row:
        raise HTTPException(404, "Editable attachment not found.")
    remove_file(row["path"])
    return {"deleted": True}
