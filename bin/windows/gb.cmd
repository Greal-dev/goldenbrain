@echo off
setlocal
if not defined GB_PYTHON set "GB_PYTHON=python"
"%GB_PYTHON%" "%~dp0..\gb" %*
