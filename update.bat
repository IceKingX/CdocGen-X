rd /s /q dist
python -c "import cdocgen; print(cdocgen.main_version.split('-')[0], end='')" > mainver.txt
python setup.py
mkdir nsisbuild || del /q nsisbuild\*
cd nsisbuild && cmake -G"MinGW Makefiles" .. && cmake --build . && cpack
cd ..
