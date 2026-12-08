@echo off
cd /d "%~dp0"
python -c "import anthropic" 2>nul || (
  echo Instalez biblioteca pentru Asistentul AI - o singura data...
  python -m pip install --quiet anthropic
)
python app.py --deschide
pause
