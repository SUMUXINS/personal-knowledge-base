"""Back up a local Codex installation and restore it into a new directory."""
import argparse
import hashlib
import json
import os
import re
import shutil
import sqlite3
import stat
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

MAGIC = b"CodexBackup1\0"
BLOCK = 4 * 1024 * 1024
TAG_BYTES = 16
HOME_FILES = ("session_index.jsonl",)
HOME_DIRS = ("sessions", "archived_sessions", "attachments", "generated_images",
             "visualizations", "memories", "memories_v2", "skills")
ACTIVE_DATABASE = "state_5.sqlite"
REFERENCE_DATABASES = ("thread_history_1.sqlite", ".codex-global-state.sqlite",
                       "goals_1.sqlite", "queue_1.sqlite", "memories_1.sqlite",
                       "memories_v2_1.sqlite", "sqlite/codex.db")
SKIP_DIRS = {"node_modules", ".venv", "__pycache__", ".local", ".git"}
SECRET_FILE = re.compile(
    r"^(?:auth\.json.*|credentials(?:\.json|\.toml)?|\.env(?:\..*)?|"
    r"\.npmrc|\.netrc|id_(?:rsa|ecdsa|ed25519)(?:\..*)?)$|"
    r"\.(?:pem|p12|pfx|key|kdbx)$", re.I
)
INVALID_WINDOWS = re.compile(r'[<>:"\\|?*\x00-\x1f]|^(?:CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])(?:\.|$)', re.I)


def secret_output(path):
    return os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb")


def secure_archive(source, target, key, decrypt=False):
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

    with source.open("rb") as incoming, secret_output(target) as outgoing:
        if decrypt:
            header = incoming.read(len(MAGIC) + 12)
            if len(header) != len(MAGIC) + 12 or not header.startswith(MAGIC):
                raise ValueError("无法识别备份格式")
            incoming.seek(-TAG_BYTES, os.SEEK_END)
            tag_offset = incoming.tell()
            cipher = Cipher(algorithms.AES(key), modes.GCM(header[len(MAGIC):], incoming.read(TAG_BYTES)))
            transform = cipher.decryptor()
            incoming.seek(len(header))
            remaining = tag_offset - len(header)
        else:
            nonce = os.urandom(12)
            header = MAGIC + nonce
            transform = Cipher(algorithms.AES(key), modes.GCM(nonce)).encryptor()
            outgoing.write(header)
            remaining = source.stat().st_size
        transform.authenticate_additional_data(header)
        while remaining > 0:
            chunk = incoming.read(min(BLOCK, remaining))
            if not chunk:
                raise ValueError("备份文件读到意外的末尾")
            outgoing.write(transform.update(chunk))
            remaining -= len(chunk)
        outgoing.write(transform.finalize())
        if not decrypt:
            outgoing.write(transform.tag)


def copy_database(source, target):
    uri = source.as_uri() + "?mode=ro"
    if source.name == "memories_1.sqlite" and not source.with_name(source.name + "-wal").exists():
        uri += "&immutable=1"
    with sqlite3.connect(uri, uri=True) as src, sqlite3.connect(target) as dst:
        src.backup(dst)
        if dst.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise ValueError(f"SQLite 快照校验失败 {source.name}")


def portable_name(name, seen):
    candidate = name
    if len(name.encode("utf-16-le")) > 240 or INVALID_WINDOWS.search(name) or name.rstrip(" .") != name:
        candidate = "file-" + hashlib.sha256(name.encode()).hexdigest()[:20]
    if candidate.casefold() in seen:
        candidate = "file-" + hashlib.sha256(name.encode()).hexdigest()[:32]
    if candidate.casefold() in seen:
        raise ValueError(f"归档文件名冲突 {name}")
    seen.add(candidate.casefold())
    return candidate


def collect(z, source, destination, manifest, excluded=None):
    if source.is_symlink():
        manifest["skipped"].append([str(source), "符号链接", os.readlink(source)])
        return
    if source.is_dir():
        z.write(source, destination)
        seen = set()
        for item in sorted(source.iterdir()):
            if item == excluded or item.name in SKIP_DIRS or item.name == ".DS_Store" or SECRET_FILE.search(item.name):
                manifest["skipped"].append([str(item), "排除项"])
                continue
            name = portable_name(item.name, seen)
            if name != item.name:
                manifest["renamed"].append([str(item), destination + "/" + name])
            collect(z, item, destination + "/" + name, manifest, excluded)
    elif source.is_file():
        z.write(source, destination)
    else:
        manifest["skipped"].append([str(source), "未找到或非常规文件"])


def export(args):
    home = args.home.resolve()
    output = args.output.resolve()
    key_file = args.key.resolve()
    if output.exists() or key_file.exists():
        raise FileExistsError("备份文件或密钥文件已存在")
    output.parent.mkdir(parents=True, exist_ok=True)
    key_file.parent.mkdir(parents=True, exist_ok=True)
    manifest = {"codex_home": str(home), "agent_skills": str(args.agent_skills),
                "projects": [], "skipped": [], "renamed": [], "sqlite_checks": []}
    with tempfile.TemporaryDirectory(prefix="codex-backup-", dir=output.parent) as temp:
        temporary = Path(temp)
        db = temporary / "state.sqlite"
        copy_database(home / ACTIVE_DATABASE, db)
        with sqlite3.connect(db) as c:
            threads = c.execute("SELECT id, cwd, archived, rollout_path FROM threads").fetchall()
            roots = [row[0] for row in c.execute("SELECT path FROM project_roots ORDER BY project_id, position")]
        manifest["threads"] = len(threads)
        manifest["archived"] = sum(bool(row[2]) for row in threads)
        paths = dict.fromkeys(roots + [row[1] for row in threads if row[1]])
        chosen = []
        for path in sorted(map(Path, paths), key=lambda p: len(p.parts)):
            if path.is_dir() and (path == Path.home() or path in Path.home().parents):
                manifest["skipped"].append([str(path), "工作目录覆盖整个用户目录，需单独选取"])
            elif path.is_dir() and not any(parent == path or parent in path.parents for parent in chosen):
                chosen.append(path)
            elif not path.is_dir():
                manifest["skipped"].append([str(path), "工作目录当前不可用"])
        archive = temporary / "snapshot.zip"
        with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=1, strict_timestamps=False) as z:
            for name in (*HOME_DIRS, *HOME_FILES):
                if (home / name).exists():
                    collect(z, home / name, f"CodexHome/{name}", manifest)
            z.write(db, f"CodexHome/{ACTIVE_DATABASE}")
            manifest["sqlite_checks"].append(ACTIVE_DATABASE)
            for name in REFERENCE_DATABASES:
                if (home / name).exists():
                    cached = temporary / "reference.sqlite"
                    copy_database(home / name, cached)
                    z.write(cached, f"Reference/{name}")
                    cached.unlink()
                    manifest["sqlite_checks"].append(name)
            for name in ("config.toml", ".codex-global-state.json", "plugins", "third-party-marketplaces"):
                if (home / name).exists():
                    collect(z, home / name, f"Reference/{name}", manifest)
            if args.agent_skills.is_dir():
                collect(z, args.agent_skills, "AgentSkills", manifest)
            if args.catalog:
                z.write(args.catalog, "Reference/projects-catalog.json")
            slug_names = set()
            for path in chosen:
                name = portable_name(path.name, slug_names)
                target = f"Projects/{name}"
                collect(z, path, target, manifest, excluded=output.parent)
                manifest["projects"].append({"mac_path": str(path), "relative": target})
            manifest["git_history"] = "Project working files copied. Git metadata must be restored separately."
            contents = set(z.namelist())
            missing = [row[0] for row in threads if not row[3] or "CodexHome/" + Path(row[3]).relative_to(home).as_posix() not in contents]
            if missing:
                raise ValueError(f"{len(missing)} 条对话缺少原文文件")
            z.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
        with zipfile.ZipFile(archive) as z:
            invalid = z.testzip()
            if invalid:
                raise ValueError("归档校验失败")
            files = sum(not i.is_dir() for i in z.infolist())
        key = os.urandom(32)
        encrypted = temporary / "snapshot.backup"
        secure_archive(archive, encrypted, key)
        with secret_output(key_file) as handle:
            handle.write(key)
        os.rename(encrypted, output)
    print(f"备份完成。{manifest['threads']} 条本地对话（归档 {manifest['archived']}），"
          f"{len(manifest['projects'])} 个工作目录，{files} 个文件。"
          f"已登记 {len(manifest['skipped'])} 项排除和 {len(manifest['renamed'])} 项重命名。")


def unpack(archive, directory):
    with zipfile.ZipFile(archive) as z:
        for member in z.infolist():
            posix = PurePosixPath(member.filename)
            if posix.is_absolute() or any(part == ".." or INVALID_WINDOWS.search(part) for part in posix.parts):
                raise ValueError("备份包含不可安全解包的路径")
            if stat.S_ISLNK(member.external_attr >> 16):
                raise ValueError("备份包含符号链接")
            target = directory.joinpath(*posix.parts)
            if member.is_dir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                with z.open(member) as src, target.open("xb") as dst:
                    shutil.copyfileobj(src, dst, BLOCK)


def rebase(staged, destination):
    manifest = json.loads((staged / "manifest.json").read_text(encoding="utf-8"))
    home = staged / "CodexHome"
    projects = [(item["mac_path"], destination / item["relative"]) for item in manifest["projects"]]
    mappings = sorted(projects + [(manifest["codex_home"], destination / "CodexHome"),
                                  (manifest["agent_skills"], destination / "AgentSkills")],
                      key=lambda pair: -len(pair[0]))
    fallback = destination / "Projects"
    (staged / "Projects").mkdir(exist_ok=True)

    def mapped(path, allow_fallback=False):
        if not isinstance(path, str):
            return path
        for old, target in mappings:
            if path == old:
                return str(target)
            if path.startswith(old + "/"):
                return str(target.joinpath(*PurePosixPath(path[len(old)+1:]).parts))
        return str(fallback) if allow_fallback and path.startswith("/") else path

    with sqlite3.connect(home / ACTIVE_DATABASE) as db:
        for thread_id, cwd, rollout in db.execute("SELECT id, cwd, rollout_path FROM threads").fetchall():
            new_cwd, new_rollout = mapped(cwd, True), mapped(rollout)
            db.execute("UPDATE threads SET cwd=?, rollout_path=? WHERE id=?", (new_cwd, new_rollout, thread_id))
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='project_roots'").fetchone():
            for project, position, path in db.execute("SELECT project_id, position, path FROM project_roots").fetchall():
                db.execute("UPDATE project_roots SET path=? WHERE project_id=? AND position=?", (mapped(path, True), project, position))
        db.execute("DELETE FROM remote_control_enrollments")
        db.commit()
        db.execute("PRAGMA journal_mode=DELETE")
    for folder in ("sessions", "archived_sessions"):
        for path in (home / folder).rglob("*.jsonl"):
            temporary = path.with_suffix(".restoring")
            with path.open("rb") as src, temporary.open("xb") as dst:
                for line in src:
                    try:
                        obj = json.loads(line)
                    except (UnicodeDecodeError, json.JSONDecodeError):
                        if line.endswith(b"\n"):
                            raise
                        break
                    if obj.get("type") in {"session_meta", "turn_context"}:
                        payload = obj.get("payload", {})
                        if "cwd" in payload:
                            payload["cwd"] = mapped(payload["cwd"], True)
                            line = (json.dumps(obj, ensure_ascii=True) + "\n").encode()
                    dst.write(line if line.endswith(b"\n") else line + b"\n")
            temporary.replace(path)
    print(f"已恢复 {manifest['threads']} 条本地对话到新的 CodexHome。")


def restore(args):
    destination = args.destination.resolve()
    if destination.exists():
        raise FileExistsError("请为恢复指定一个尚不存在的目录")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="codex-restore-", dir=destination.parent) as temp:
        temporary = Path(temp)
        archive, staged = temporary / "snapshot.zip", temporary / "restored"
        key = args.key.read_bytes()
        if len(key) != 32:
            raise ValueError("备份密钥格式有误")
        secure_archive(args.archive, archive, key, decrypt=True)
        staged.mkdir()
        unpack(archive, staged)
        rebase(staged, destination)
        if destination.exists():
            raise FileExistsError("目标目录已存在")
        os.rename(staged, destination)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    backup = sub.add_parser("export")
    backup.add_argument("--home", type=Path, default=Path.home() / ".codex")
    backup.add_argument("--agent-skills", type=Path, default=Path.home() / ".agents" / "skills")
    backup.add_argument("--catalog", type=Path)
    backup.add_argument("--output", type=Path, required=True)
    backup.add_argument("--key", type=Path, required=True)
    backup.set_defaults(run=export)
    recover = sub.add_parser("restore")
    recover.add_argument("--archive", type=Path, required=True)
    recover.add_argument("--key", type=Path, required=True)
    recover.add_argument("--destination", type=Path, required=True)
    recover.set_defaults(run=restore)
    args = parser.parse_args()
    args.run(args)


if __name__ == "__main__":
    main()
