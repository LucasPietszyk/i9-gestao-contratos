#!/bin/bash
# Super App de Contratos - DEMONSTRAÇÃO com dados fictícios (Mac), porta 8003
# Para testar a experiência com todos os perfis sem mexer na base real.
# Dois cliques: atualiza o que for preciso, reinicia o app e abre o navegador.
cd "$(dirname "$0")"
export PATH="/opt/homebrew/bin:/usr/local/bin:/Library/Frameworks/Python.framework/Versions/Current/bin:$PATH"

# se o Super App já estiver rodando, para a versão antiga para subir a nova
PID=$(lsof -tiTCP:8003 -sTCP:LISTEN 2>/dev/null | head -1)
if [ -n "$PID" ]; then
  if ps -p "$PID" -o command= | grep -q "manage.py runserver"; then
    echo "Reiniciando a demonstração..."; kill "$PID"; sleep 2
  else
    echo "A porta 8003 está ocupada por outro programa. Feche-o e tente de novo."; read -r -p "Enter para fechar"; exit 1
  fi
fi
# trava contra duas janelas iniciando ao mesmo tempo (trava velha, de mais de 10 min, é descartada)
[ -d .iniciando.lock ] && [ -n "$(find .iniciando.lock -maxdepth 0 -mmin +10 2>/dev/null)" ] && rmdir .iniciando.lock
if ! mkdir .iniciando.lock 2>/dev/null; then
  echo "O app já está sendo iniciado em outra janela. Pode fechar esta."; exit 0
fi
trap 'rmdir .iniciando.lock 2>/dev/null' EXIT INT TERM HUP

PY=""
for c in python3.13 python3.12 python3.11 python3.10 python3.14 python3; do
  if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)' 2>/dev/null; then PY="$c"; break; fi
done
if [ -z "$PY" ] && [ ! -x .venv/bin/python ]; then
  echo "Este Mac não tem Python 3.10 ou mais novo."
  echo "Instale o Python 3.12 em https://www.python.org/downloads/ e dê dois cliques neste arquivo de novo."
  read -r -p "Enter para fechar"; exit 1
fi
if [ ! -x .venv/bin/python ]; then
  echo "Preparando o ambiente pela primeira vez (1 a 3 minutos)..."
  rm -rf .venv
  "$PY" -m venv .venv || { echo "Falha ao criar o ambiente."; read -r -p "Enter para fechar"; exit 1; }
fi
if ! cmp -s requirements.txt .venv/requirements.instalado; then
  echo "Instalando ou atualizando componentes..."
  .venv/bin/python -m pip install --quiet --upgrade pip && .venv/bin/python -m pip install --quiet -r requirements.txt \
    && cp requirements.txt .venv/requirements.instalado \
    || { echo "Falha ao instalar as dependências."; read -r -p "Enter para fechar"; exit 1; }
fi
echo "Usando $(.venv/bin/python --version)"
export DJANGO_DEBUG=1
# dados reais ficam FORA do repositório: SUPERAPP_DADOS, ou a pasta dados-superapp ao lado (ou um nível acima)
DADOS="${SUPERAPP_DADOS:-}"
for d in "$(cd .. && pwd)/dados-superapp" "$(cd ../.. && pwd)/dados-superapp"; do
  [ -z "$DADOS" ] && [ -d "$d" ] && DADOS="$d"
done
[ -z "$DADOS" ] && DADOS="$(cd .. && pwd)/dados-superapp"
mkdir -p "$DADOS"
export DATABASE_URL="sqlite:///$DADOS/db_demo.sqlite3"
.venv/bin/python manage.py migrar_com_backup
.venv/bin/python manage.py seed_demo   # cria só na primeira vez; zerar: seed_demo --reset
(sleep 4; open http://127.0.0.1:8003) &
echo ""
echo "DEMONSTRAÇÃO no ar em http://127.0.0.1:8003  -  usuários: diretoria, gestor, pcp, obra, comercial, financeiro, suprimentos  -  senha: demo1234"
echo "Para parar: feche esta janela ou aperte Ctrl+C."
.venv/bin/python manage.py runserver 127.0.0.1:8003
