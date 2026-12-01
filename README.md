# Análisis y estimación de precios de alojamientos Airbnb en Latinoamérica
**Proyecto de análisis de datos para explorar anuncios y comparar precios actuales de alojamientos de Airbnb en Latinoamérica.**

**Curso:** Samsung Innovation Campus – Módulo de Python (Ecuador 2026)
**Sección:** EC-A

---

## 👥 Integrantes del Grupo
- Mateo Gallegos
- Niurka Roca
- Geanella Santana
- Mauro García
- Jeanpierre Cedeño

---

## 📝 Descripción del Proyecto

Fair Lodging analiza anuncios de Airbnb de Latinoamérica para explorar sus características y comparar los precios por noche con cotizaciones actuales en USD. El proyecto incluye notebooks para limpiar y explorar los datos, y scripts para consultar precios, combinar los resultados y generar un archivo unificado para el análisis.

---

## ⚙️ Instrucciones de Instalación y Ejecución

### Requisitos
- **Python 3.13 o superior**
- **Dependencias de Python:** especificadas en `requirements.txt`
- **Jupyter Notebook** para ejecutar los notebooks (se instala como dependencia)
- **Chromium de Playwright** solo si se va a ejecutar el script de consulta de precios

### 🪜 Pasos de Ejecución

1. **Clonar el repositorio y entrar en la carpeta del proyecto:**
   ```bash
   git clone https://github.com/fundestpuente/SIC26-Analisis-de-ofertas-y-precios-de-propiedades-en-AIRBNBs-.git
   cd SIC26-Analisis-de-ofertas-y-precios-de-propiedades-en-AIRBNBs-
   ```
2. **Instalar las dependencias:**
   ```bash
   python -m pip install -r requirements.txt
   ```

3. **(Opcional) Instalar Chromium si se ejecutará el recolector de precios:**
   ```bash
   playwright install chromium
   ```

4. **Ejecutar el flujo de análisis:**
   - Abrir `notebooks/notebook 01 limpieza.ipynb` y ejecutar sus celdas para limpiar los datos.
   - Para recolectar cotizaciones, ejecutar desde la raíz del proyecto:
     ```bash
     python src/intento_dolarizar.py 0 355
     ```
     Los argumentos indican el rango de filas que se consultará. Si se omiten, se usa el rango configurado en el script.
   - Para combinar los lotes de cotizaciones:
     ```bash
     python src/intento_dolarizar.py unir
     ```
   - Para unir las cotizaciones con el inventario limpio y validar los precios:
     ```bash
     python src/unificar_precios.py --datos data --salida data/airbnb_latam_unificado.csv
     ```
   - Abrir `notebooks/notebook 02 exploracion USD.ipynb` para explorar y visualizar los resultados.

---

## 📂 Estructura del Código
```
SIC26-Analisis-de-ofertas-y-precios-de-propiedades-en-AIRBNBs-/
│
├── data/                              # datos originales, limpios y cotizaciones CSV
├── notebooks/                         # notebooks de limpieza y exploración
│   ├── notebook 01 limpieza.ipynb
│   └── notebook 02 exploracion USD.ipynb
├── src/                               # scripts para recolectar y unificar precios
│   ├── intento_dolarizar.py
│   └── unificar_precios.py
├── requirements.txt                   # dependencias de Python
└── README.md
```

---

## ✅ Herramientas Implementadas
- **Lenguaje:** Python 3.13+
- **Librerías:** `pandas`, `numpy`, `matplotlib`, `playwright`
- **Entorno de análisis:** Jupyter Notebook / VS Code
- **Control de versiones:** Git y GitHub

---

## 🌱 Impacto del Proyecto

El proyecto organiza información de anuncios y cotizaciones de alojamientos para facilitar la exploración de precios y características del mercado en Latinoamérica. Sus resultados ofrecen referencias basadas en datos para apoyar el análisis de tarifas, sin reemplazar la evaluación de cada propiedad y sus condiciones particulares.
