# Clima Pajonales (Python)

Pronóstico de lluvia con probabilidad (Open-Meteo ensembles + MET Norway), lectura de la
estación Davis de El Triunfo (WeatherLink v2) y datos horarios del IDEAM. Todo gratis.

## Cómo funciona (opción 3: GitHub Actions + resultados en el repositorio)
Cada hora GitHub ejecuta `python run.py todo`, guarda los CSV en `data/` y regenera `docs/index.html`.
Una fuente caída no detiene las demás.

## Puesta en marcha (una sola vez)
1. Cree un repositorio **privado** en GitHub y suba esta carpeta.
2. Settings > Secrets and variables > Actions > New repository secret:
   - `WEATHERLINK_KEY` y `WEATHERLINK_SECRET` (API v2 de WeatherLink)
   - `CLIMA_CONTACTO` (un correo de contacto; MET Norway lo exige en el User-Agent)
3. Pestaña Actions > "clima" > Run workflow (primera corrida manual).
4. Mire `data/` y `docs/index.html` en el repositorio. Para ver el panel descargue `index.html`
   (en un repositorio privado GitHub Pages es de pago; no se usa).

## Ya tiene Python y Git: comandos en su computador
    cd clima_py
    git init && git add . && git commit -m "clima python"
    git branch -M main
    git remote add origin <URL-del-repositorio-privado>
    git push -u origin main
(El repositorio vacío se crea antes en github.com; luego agregue los 3 Secrets y ejecute el flujo.)

## Correr a mano (opcional)
    pip install -r requirements.txt
    set WEATHERLINK_KEY=...   (Windows; no lo escriba en archivos)
    python run.py pronostico      # o: davis | ideam | panel | todo
    python -m pytest tests

## Reglas de datos
- Un campo vacío o un día sin dato NO se toma como 0 mm (en el IDEAM y en la Davis solo se guardan valores presentes).
- Pluviómetros manuales: `data/Precipitaciones.xlsx` (hojas Precipitacion y Ubicaciones) -> `python run.py pluviometros`
  genera `data/pluviometros_diario.csv` (estado LECTURA / SIN_LECTURA / DUDOSA) y `data/lluvia_finca_diaria.csv`.
  Blanco = 0 mm; '-' = sin lectura; día sin fila = 0 mm. Un 0 mm es DUDOSO (sin lectura) si >= 2 pluviómetros a <= 5 km
  marcaron >= 10 mm ese día. Esos 3 números son de este código (no del usuario): se cambian en `clima/pluviometros.py`.
  Para actualizar: reemplace `data/Precipitaciones.xlsx` y súbalo (git add/commit/push); el flujo lo procesa solo.

## Limitaciones conocidas
- Sus llaves de WeatherLink no incluyen `/historic` (403): la Davis solo da la lectura actual, el histórico se acumula desde que el flujo empieza a correr.
- Los nombres de modelos de Open-Meteo (`ecmwf_ifs025`, `gfs025`) y la lectura de MET Norway/WeatherLink no se pudieron probar contra la red desde el entorno de desarrollo; la primera corrida en Actions lo confirma. Si un modelo falla, el log lo dice.

## Pendiente
Alertas por umbral de labor, verificación del pronóstico contra lo observado, diseño completo del panel anterior.
