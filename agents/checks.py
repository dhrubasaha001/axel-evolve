"""Black-box acceptance checks for standard-library Python CLI applications."""
import json
import re
import subprocess
import uuid

IMAGE = "python:3.12-slim"

# Only the application and one input enter the container, never the expected output.
HARNESS = """
import json, pathlib, subprocess, sys
files, data = json.load(sys.stdin)
for name, source in files.items():
    pathlib.Path(name).write_text(source, encoding='utf8')
with open('out', 'w+b') as out, open('err', 'w+b') as err:
    try:
        proc = subprocess.run([sys.executable, '-B', 'app.py'], input=data.encode(),
                              stdout=out, stderr=err, timeout=6)
    except subprocess.TimeoutExpired:
        print(json.dumps([124, '', 'Time limit exceeded']))
    else:
        out.seek(0)
        err.seek(0)
        print(json.dumps([proc.returncode, out.read(8193).decode(errors='replace'),
                          err.read(2048).decode(errors='replace')]))
"""


def validate_files(files):
    if not isinstance(files, dict) or "app.py" not in files or len(files) > 12:
        raise ValueError("Expected a JSON object of Python files including app.py")
    for name, source in files.items():
        if not re.fullmatch(r"[a-z][a-z0-9_]{0,47}\.py", name) or name.split('.')[0] in {
            "con", "prn", "aux", "nul", *(f"{p}{i}" for p in ("com", "lpt") for i in range(10))
        }:
            raise ValueError("Use simple lowercase Python filenames")
        if not isinstance(source, str) or not source.strip():
            raise ValueError("Each file must contain source text")
    if len(json.dumps(files)) > 48000:
        raise ValueError("Application exceeds size limit")
    return files


def validate_cases(cases):
    if not isinstance(cases, list) or not 1 <= len(cases) <= 20:
        raise ValueError("Provide 1 to 20 acceptance cases")
    for item in cases:
        if not isinstance(item, dict) or set(item) != {"stdin", "stdout"} or any(
            not isinstance(v, str) or len(v.encode()) > 8000 for v in item.values()
        ):
            raise ValueError("Each case needs stdin and stdout strings up to 8000 bytes")
    return cases


def check(files, cases):
    validate_files(files)
    failures = []
    for index, case in enumerate(validate_cases(cases), 1):
        name = "axel-" + uuid.uuid4().hex
        command = [
            "docker", "run", "--rm", "--pull=never", "-i", "--name", name,
            "--network=none", "--read-only", "--cap-drop=ALL", "--security-opt=no-new-privileges",
            "--memory=192m", "--memory-swap=192m", "--cpus=1", "--pids-limit=32",
            "--user=65534:65534", "--tmpfs=/tmp:rw,noexec,nosuid,size=8m,mode=1777",
            "-w", "/tmp", IMAGE, "python", "-I", "-c", HARNESS,
        ]
        try:
            run = subprocess.run(command, input=json.dumps([files, case["stdin"]]),
                                 text=True, capture_output=True, timeout=30)
        except subprocess.TimeoutExpired:
            subprocess.run(["docker", "rm", "-f", name], capture_output=True, timeout=10)
            raise RuntimeError("Container timed out. Resume after checking Docker.") from None
        if run.returncode:
            raise RuntimeError("Docker unavailable: " + run.stderr[:500])
        code, output, errors = json.loads(run.stdout)
        if code or output != case["stdout"]:
            failures.append(dict(case=index, exit_code=code, actual=output[:1000], error=errors))
    return failures
