# Installation and Execution Guide

The complete beginner-friendly guide is in [README.md](../README.md) sections 1–9.
This page is a compact checklist with the exact PowerShell commands.

```powershell
# 1. Python 3.11+ (tick "Add python.exe to PATH" in the installer)
python --version

# 2. open the folder in VS Code
code .

# 3. virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 4. dependencies
pip install -r requirements.txt

# 5. sample files (runtime\A..D\shared\*_2MB.bin)
python scripts/generate_test_files.py

# 6. four peers on one laptop (opens 4 windows)
powershell -ExecutionPolicy Bypass -File scripts\start_four_peers.ps1
#    ...or manually, one per terminal:
python main.py --name A --port 5000 --ip 127.0.0.1
python main.py --name B --port 5001 --bootstrap 127.0.0.1:5000
python main.py --name C --port 5002 --bootstrap 127.0.0.1:5000
python main.py --name D --port 5003 --bootstrap 127.0.0.1:5000

# 7. inside every peer
/shareall
/files
/chunks A_file1_2MB.bin
/get C_file1_2MB.bin

# 8. packet loss test
/loss 10
/loss 0

# 9. peer failure test: start peers with --demo, run /get <file> --remote, close a source window

# 10. tests, experiments, graphs
python -m pytest -q
python scripts/run_experiments.py all
python scripts/generate_graphs.py

# 11. leave safely
/leave
```

Multiple laptops: see README §4–5 and [TROUBLESHOOTING.md](TROUBLESHOOTING.md).
