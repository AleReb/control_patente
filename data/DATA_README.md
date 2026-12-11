# Datos

## Procedencia

`data/cl_plates/` contiene 25 fotos de patentes chilenas descargadas de Wikimedia Commons con `scripts/download_commons.py`, usadas solo para pruebas. Cada una conserva su licencia original (ver [cl_plates/CREDITS.md](cl_plates/CREDITS.md)); **no** están bajo la licencia del proyecto.

## Datos generados por el sistema – no se publican

El sistema en operación genera registros de eventos (patente, fecha/hora, dirección entrada/salida y eventualmente imágenes). **Una patente asociada a lugar y hora puede constituir un dato personal**, porque permite identificar indirectamente a una persona.

Por eso, y de acuerdo con la propuesta C+ ("datos que no deben liberarse automáticamente"):

- las bases de datos de eventos (`*.db`), capturas y videos **no se suben** a este repositorio (ver `.gitignore`);
- cualquier publicación futura de datos derivados debe pasar por una evaluación previa de protección de datos y, si procede, anonimización;
- si en el futuro se publica una base de datos abierta (por ejemplo, conteos agregados y anónimos), se hará bajo **ODbL-1.0**, con su propio aviso de uso y archivo de procedencia.
