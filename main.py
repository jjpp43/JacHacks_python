from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import subprocess
import tempfile
import os
import re
import shutil
import sys

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["POST"],
    allow_headers=["*"],
)


class RunRequest(BaseModel):
    code: str


def inject_walker_steps(code: str) -> str:
    lines = code.split("\n")
    out = []
    current_walker = None
    walker_brace_depth = 0
    depth = 0

    for line in lines:
        opens = line.count("{")
        closes = line.count("}")

        walker_match = re.match(r"^\s*walker\s+(\w+)\s*\{", line)
        if walker_match:
            current_walker = walker_match.group(1)
            walker_brace_depth = depth + opens - closes

        if current_walker:
            new_depth = depth + opens - closes
            if new_depth < walker_brace_depth:
                current_walker = None

        ability_match = (
            re.search(r"can\s+\w+\s+with\s+(\w+)\s+entry\s*\{", line)
            if current_walker
            else None
        )

        out.append(line)
        depth += opens - closes

        if ability_match and current_walker:
            node_type = ability_match.group(1)
            indent = (re.match(r"^(\s*)", line) or re.match(r"^()", line)).group(1) + "    "
            out.append(f"{indent}_sname = here.name if hasattr(here, 'name') else '';")
            out.append(
                f"{indent}print('__STEP__{{\"walker\":\"{current_walker}\",\"nodeType\":\"{node_type}\",\"id\":\"' + str(_sname) + '\"}}');"
            )

    return "\n".join(out)


@app.get("/debug")
def debug():
    bin_dir = os.path.dirname(sys.executable)
    return {
        "sys.executable": sys.executable,
        "bin_dir": bin_dir,
        "bin_dir_contents": os.listdir(bin_dir) if os.path.isdir(bin_dir) else [],
        "which_jac": shutil.which("jac"),
        "PATH": os.environ.get("PATH", ""),
    }


@app.post("/run")
def run_jac(req: RunRequest):
    injected = inject_walker_steps(req.code)
    with tempfile.NamedTemporaryFile(suffix=".jac", mode="w", delete=False) as f:
        f.write(injected)
        tmp = f.name

    try:
        # Use sys.executable -m jaclang to avoid PATH issues entirely
        result = subprocess.run(
            [sys.executable, "-m", "jaclang", "run", tmp],
            capture_output=True,
            text=True,
            timeout=10,
        )
        return {"output": result.stdout, "error": result.stderr}
    except subprocess.TimeoutExpired:
        return {"output": "", "error": "Execution timed out"}
    except FileNotFoundError as e:
        return {"output": "", "error": str(e)}
    finally:
        os.unlink(tmp)
