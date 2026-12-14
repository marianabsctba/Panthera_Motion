import os
import sys
import tempfile
from pathlib import Path

# Dados de teste numa pasta temporaria, antes de importar o app.
os.environ["PM_DADOS"] = tempfile.mkdtemp(prefix="pm_teste_")
os.environ["PM_COMFY_URL"] = "http://127.0.0.1:9"  # porta fechada: nenhum teste fala com motor real
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
