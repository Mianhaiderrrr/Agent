from pathlib import Path
import ast, re, hashlib

root = Path(r"C:\CreatorStudioAI\agent")
files = [
    "app/local_auth.py",
    "app/local_security.py",
    "app/main.py",
    "app/static/index.html"
]

for name in files:
    p = root / name
    raw = p.read_bytes()
    src = raw.decode("utf-8-sig")
    print(f"\n===== {name} =====")
    print("SHA256:", hashlib.sha256(raw).hexdigest())

    patterns = {
        "iterations": r"(?i).{0,70}(?:310000|pbkdf2|iterations).{0,100}",
        "cookie": r"(?i).{0,60}(?:httponly|samesite|secure|max_age).{0,100}",
        "csrf": r"(?i).{0,70}(?:x-jarvis-request|origin|same.origin).{0,100}",
        "host": r"(?i).{0,60}(?:host|loopback|localhost).{0,100}",
    }

    for label, pattern in patterns.items():
        matches = re.findall(pattern, src)
        if matches:
            print(f"-- {label} --")
            for line in matches[:12]:
                print(line.strip())

    if name.endswith("local_auth.py"):
        try:
            tree = ast.parse(src)
            for node in ast.walk(tree):
                if isinstance(node, ast.Call):
                    text = ast.get_source_segment(src, node) or ""
                    if any(x in text.lower() for x in ("pbkdf2", "310000")):
                        print("HASH_CALL:", text[:500])
        except Exception as e:
            print("AST_DIAGNOSTIC:", repr(e))
