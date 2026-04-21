@echo off
setlocal
set PYTHONPATH=%~dp0

if "%1"=="" goto help
if "%1"=="install" goto install
if "%1"=="dev" goto dev
if "%1"=="test" goto test
if "%1"=="lint" goto lint
if "%1"=="typecheck" goto typecheck
if "%1"=="run" goto run
if "%1"=="init-schema" goto init-schema
if "%1"=="up" goto up
if "%1"=="down" goto down
goto help

:install
pip install -r requirements.txt
goto end

:dev
pip install -r requirements-dev.txt
goto end

:test
python -m pytest tests/ -v --tb=short
goto end

:lint
ruff check .
goto end

:typecheck
mypy core/ db/ llm/ graph/ app/
goto end

:run
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
goto end

:init-schema
python -m db.init_schema --sample-data
goto end

:up
docker compose up --build -d
goto end

:down
docker compose down
goto end

:help
echo Usage: run.bat [command]
echo.
echo Commands:
echo   install       Install runtime dependencies
echo   dev           Install dev dependencies (includes test/lint tools)
echo   test          Run pytest suite
echo   lint          Run ruff linter
echo   typecheck     Run mypy type checker
echo   run           Start uvicorn dev server on port 8000
echo   init-schema   Initialize Neo4j schema + load sample data
echo   up            Docker compose up (API + Neo4j)
echo   down          Docker compose down
goto end

:end
endlocal
