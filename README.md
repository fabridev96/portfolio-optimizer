# Portfolio Optimizer

API REST en Python que estima un portafolio óptimo a partir de retornos diarios.
Recibe un CSV con los retornos de un universo de activos, un nivel máximo de riesgo
y un peso máximo por activo, y devuelve los pesos del portafolio.

- **Servicio desplegado:** https://rlpflp7psv2enwjg7wlzyi5sny0fdbaf.lambda-url.us-east-2.on.aws
- **Documentación interactiva:** `/docs` (OpenAPI generado por FastAPI)

## Uso

```bash
curl -X POST https://rlpflp7psv2enwjg7wlzyi5sny0fdbaf.lambda-url.us-east-2.on.aws/optimize-portfolio \
  -H "Content-Type: multipart/form-data" \
  -F "file=@returns.csv" \
  -F "risk_level=1.0" \
  -F "max_weight=0.15"
```

| Parámetro    | Tipo  | Significado                                                              |
| ------------ | ----- | ------------------------------------------------------------------------ |
| `file`       | CSV   | Retornos diarios. Primera columna: fecha. Encabezado: un ticker por columna. |
| `risk_level` | float | Volatilidad diaria máxima del portafolio, **en porcentaje**. `1.0` = 1 % diario (≈ 15,9 % anualizado). |
| `max_weight` | float | Peso máximo por activo, entre 0 y 1. `0.15` = 15 %.                      |

Respuesta (`200`):

```json
{
  "optimal_portfolio": {
    "SPY US Equity": 0.0,
    "QQQ US Equity": 0.15,
    "BIL US Equity": 0.15
  }
}
```

Los pesos suman 1, incluyen todos los tickers del archivo (con `0.0` los que quedan
afuera) y están redondeados a 4 decimales.

Errores:

| Código | Cuándo                                                                         |
| ------ | ------------------------------------------------------------------------------ |
| `413`  | El archivo supera 4 MB.                                                        |
| `422`  | Falta un parámetro o es inválido, el archivo no es un CSV de retornos, o las restricciones son imposibles de cumplir. |

Cuando las restricciones son imposibles, el mensaje dice por qué y qué valor sí
funcionaría. Por ejemplo:

```json
{
  "detail": "risk_level=0.1 is too low: with max_weight=0.15 the lowest daily volatility achievable is 0.2529 %."
}
```

## Método de optimización y por qué lo elegí

Usé el modelo de **media-varianza de Markowitz**, solo con posiciones largas, en su
versión "máximo retorno para un presupuesto de riesgo":

```
maximizar    μᵀw                    retorno diario esperado
sujeto a     √(wᵀΣw) ≤ risk_level   volatilidad diaria del portafolio
             Σ wᵢ = 1               totalmente invertido
             0 ≤ wᵢ ≤ max_weight    sin ventas en corto, con tope por activo
```

**Por qué este modelo**

- Los dos parámetros del endpoint se traducen de forma directa en restricciones:
  `risk_level` es el presupuesto de riesgo y `max_weight` es el tope de concentración.
- El problema es convexo (objetivo lineal y una restricción cónica de segundo orden).
  El solver devuelve el óptimo global o demuestra que no hay solución, sin depender
  de un punto inicial. Eso permite responder con un error claro en lugar de un
  portafolio dudoso.
- Es rápido (menos de 100 ms para 12 activos) y fácil de explicar a quien usa
  el resultado.

**Métrica de riesgo: volatilidad diaria**

Elegí la desviación estándar de los retornos diarios, en porcentaje, porque está en
la misma frecuencia que los datos, es la métrica natural de Markowitz y mantiene el
problema convexo. No la anualizo para no asumir una convención de días por año; la
equivalencia es `anual ≈ diaria × √252`.

**Estimación de los insumos**

- **Retornos esperados (μ):** media muestral de cada activo.
- **Covarianza (Σ):** conservo la volatilidad muestral de cada activo y aplico
  _shrinkage_ de Ledoit-Wolf solo a las correlaciones. Con pocas fechas por activo,
  las correlaciones muestrales son ruidosas y el optimizador tiende a explotar ese
  ruido.

  Probé primero el shrinkage estándar sobre la covarianza completa y lo descarté:
  empuja todas las varianzas hacia el promedio, así que en un universo que mezcla
  caja, bonos y acciones hace ver a un ETF de letras del Tesoro varias veces más
  riesgoso de lo que es.

**Alternativas que consideré**

- **CVaR (Rockafellar-Uryasev):** mide mejor el riesgo de cola, pero necesita mucha
  más historia que unas pocas decenas de fechas para estimar la cola con confianza.
- **Black-Litterman:** mejora la estimación de retornos, pero requiere pesos de
  mercado y _views_ que el endpoint no recibe.
- **Mínima varianza:** no usa los retornos esperados, pero ignora `risk_level` como
  presupuesto. La uso solo como paso previo para saber cuál es el menor riesgo
  alcanzable.

**Limitaciones conocidas**

- La media muestral es un estimador muy ruidoso del retorno esperado, y la
  optimización de media-varianza amplifica ese error. Con ventanas cortas, el
  resultado favorece a los activos que subieron en la muestra.
- No considera costos de transacción, rebalanceo ni restricciones por clase de activo.
- Los pasos siguientes naturales serían contraer las medias (James-Stein o
  Black-Litterman), validar fuera de muestra y permitir elegir la métrica de riesgo.

## Decisiones de diseño

- **Filas incompletas:** se descartan las fechas en las que falta el retorno de algún
  ticker (la primera fila de un archivo de retornos suele venir vacía), para medir
  todos los activos sobre las mismas fechas.
- **Validación estricta:** tickers duplicados, columnas sin números o valores
  infinitos se rechazan con `422` en lugar de corregirse en silencio.
- **Separador:** se detecta solo (coma, punto y coma o tabulación).
- **Contrato exacto:** la respuesta tiene únicamente la clave `optimal_portfolio`,
  como pide el enunciado.
- **Concurrencia:** el endpoint es síncrono (`def`), así FastAPI lo ejecuta en un
  hilo y el cálculo no bloquea el event loop.

## Ejecutar en local

Con Docker:

```bash
docker build -t portfolio-optimizer .
docker run --rm -p 8080:8080 portfolio-optimizer
```

Con Python 3.13:

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
uvicorn app.main:app --port 8080
```

Prueba rápida con el archivo de muestra (datos sintéticos):

```bash
curl -X POST http://localhost:8080/optimize-portfolio \
  -F "file=@sample/returns_sample.csv" \
  -F "risk_level=0.3" \
  -F "max_weight=0.15"
```

## Pruebas

```bash
pytest -q        # 26 pruebas: optimizador y API
ruff check .     # linter
```

Las pruebas verifican que los pesos cumplan todas las restricciones, que un
presupuesto de riesgo mayor nunca baje el retorno esperado, que el presupuesto se
use completo cuando limita, y los casos de error (parámetros inválidos, archivos
que no son retornos, restricciones imposibles, límite de tamaño).

## Estructura

```
app/
  main.py        API (FastAPI): validación de parámetros y errores HTTP
  parsing.py     lectura y validación del CSV
  optimizer.py   estimación de insumos y optimización (cvxpy)
tests/           pruebas del optimizador y de la API
sample/          CSV de muestra con datos sintéticos
Dockerfile       imagen del servicio (corre igual en local y en AWS Lambda)
template.yaml    infraestructura del despliegue (AWS SAM)
.github/         integración continua (ruff + pytest)
```

## Despliegue

El mismo contenedor corre en AWS Lambda, con AWS Lambda Web Adapter, detrás de una
Function URL pública. La infraestructura está definida en `template.yaml` (AWS SAM):

```bash
sam build
sam deploy --stack-name portfolio-optimizer --resolve-image-repos --capabilities CAPABILITY_IAM
```

Un evento programado llama a `/health` cada 5 minutos para mantener un entorno
activo. Sin eso, la primera llamada después de un rato sin uso tarda entre 2 y 7
segundos por el arranque en frío de Lambda. Con el entorno activo, el cálculo toma
unos 30 ms para 12 activos y 502 fechas.

## Uso de IA

Desarrollado con asistencia de IA (Claude Code), como permite el enunciado. Las
decisiones de diseño y la revisión son mías.
