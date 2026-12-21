@echo off
pyside6-rcc src\resources.qrc -o src\resources_rc.py
call :iter
cd src
python zoxel.py
cd ..
goto :eof

:iter
for %%f in (*.ui) do pyside6-uic %%~dpnxf -o %%~dpf\ui_%%~nf.py
  for /D %%d in (*) do (
    cd %%d
    call :iter
    cd ..
  )
exit /b
