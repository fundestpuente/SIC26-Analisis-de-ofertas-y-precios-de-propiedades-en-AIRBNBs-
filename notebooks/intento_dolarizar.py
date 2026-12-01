"""
Scraper de precios actuales (USD) para los anuncios de airbnb_latam_limpio_copy.csv

- Lee el CSV limpio del grupo y NUNCA lo modifica.
- Si un anuncio no tiene precio en las primeras fechas, prueba las siguientes
  de FECHAS_A_PROBAR (incluye una opción de 2 noches para anuncios con mínimo).
- Escribe los resultados en CSV_SALIDA, guardando cada GUARDAR_CADA anuncios.
- Si se corta (bloqueo, internet, Ctrl+C), al volver a correrlo continúa
  desde donde quedó: salta los anuncios que ya tienen 'estado'.

Requisitos:
    pip install pandas playwright
    playwright install chromium
"""

import os
import glob
import random
import sys
import re
import time
from datetime import date, timedelta

import pandas as pd
from playwright.sync_api import sync_playwright, TimeoutError as PWTimeout, Error as PWError

# ============ 1. CONFIGURACIÓN ============
# Rutas armadas desde la ubicación del script (notebooks/) hacia data/
CARPETA_DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data")
CSV_ENTRADA = os.path.join(CARPETA_DATA, "airbnb_latam_limpio_copy.csv")
CSV_UNIDO = os.path.join(CARPETA_DATA, "airbnb_latam_precios_hoy.csv")

# Rango por defecto (si no se pasan argumentos). Fila 0 = primera fila del CSV.
INICIO, FIN = 271, 315

DOMINIO = "https://www.airbnb.com.ec"
ADULTOS = 1
MONEDA = "USD"

# Se prueban en orden hasta que una dé precio. Todas de 1 noche, entre semana,
# evitando Navidad/Año Nuevo, Carnaval (8-9 feb 2027) y Semana Santa (fin de marzo 2027).
# Si Airbnb avisa "estadía mínima de N noches", el código alarga la reserva solo.
FECHAS_A_PROBAR = [
    ("2026-12-15", "2026-12-16"),   # mar
    ("2026-12-17", "2026-12-18"),   # jue
    ("2027-01-12", "2027-01-13"),   # mar
    ("2027-01-14", "2027-01-15"),   # jue
    ("2027-01-19", "2027-01-20"),   # mar
    ("2027-01-20", "2027-01-23"),   # mié-vie (3 noches)
    ("2027-01-26", "2027-01-27"),   # mar
    ("2027-02-02", "2027-02-03"),   # mar
    ("2027-02-04", "2027-02-07"),   # mié-sáb (3 noches)
    ("2027-02-08", "2027-02-09"),   # dom-lun (2 noches)
    ("2027-02-09", "2027-02-11"),   # lun-mié (2 noches)
    ("2027-02-16", "2027-02-17"),   # mar
    ("2027-02-23", "2027-02-24"),   # mar
    ("2027-03-02", "2027-03-03"),   # mar
    ("2027-03-09", "2027-03-10"),   # mar
    ("2027-04-13", "2027-04-14"),   # mar
]


HEADLESS = False                   # False = ves el navegador (útil para revisar)
LIMITE_PRUEBA = None              # un número para probar con pocos (ej. 5)
PAUSA_MIN, PAUSA_MAX = 4, 9       # segundos al azar entre anuncios
PAUSA_ENTRE_FECHAS = (2, 4)       # segundos al azar entre un intento de fecha y otro
GUARDAR_CADA = 10
TIMEOUT_CARGA = 5_000            # ms para cargar la página
TIMEOUT_PRECIO = 5_000           # ms para que aparezca el precio

CARPETA_DEBUG = os.path.join(CARPETA_DATA, "debug_capturas")   # capturas de los que fallan

SELECTOR_PANEL = '[data-testid="book-it-default"]'
ELIMINADO = re.compile(r"(Eliminamos la página|página que buscas|can.t seem to find|"
                       r"page you.re looking for|no longer exists)", re.IGNORECASE)
INACTIVO = re.compile(r"(no está disponible|ya no está disponible|isn.t available|no longer available"
                      r"|no se puede reservar|not available)", re.IGNORECASE)
MINIMO = re.compile(r"(?:estad[ií]a m[ií]nima es de|minimum stay is)\s+(\d+)\s+(?:noches?|nights?)",
                    re.IGNORECASE)
MAX_NOCHES = 7                    # si el mínimo es mayor que esto, se rinde
NOCHE = re.compile(r"(noche|night)", re.IGNORECASE)
MONTO = re.compile(r"\$\s*([\d.,]+)")
N_NOCHES = re.compile(r"(?:por|for)\s+(\d+)\s+(?:noches?|nights?)", re.IGNORECASE)


# ============ 2. FUNCIONES ============
def armar_url(id_anuncio, check_in, check_out):
    return (f"{DOMINIO}/rooms/{id_anuncio}"
            f"?check_in={check_in}&check_out={check_out}"
            f"&adults={ADULTOS}&currency={MONEDA}")


def noches_entre(check_in, check_out):
    return (date.fromisoformat(check_out) - date.fromisoformat(check_in)).days


def texto_a_numero(txt):
    """'1,234' / '1.234' / '673' / '1.234,50' / '1,234.50' → float."""
    txt = txt.strip().rstrip(".,")
    if "," in txt and "." in txt:
        if txt.rfind(",") > txt.rfind("."):      # el último separador es el decimal
            txt = txt.replace(".", "").replace(",", ".")
        else:
            txt = txt.replace(",", "")
    elif "," in txt:
        txt = txt.replace(",", "") if len(txt.split(",")[-1]) == 3 else txt.replace(",", ".")
    elif "." in txt:
        if len(txt.split(".")[-1]) == 3:
            txt = txt.replace(".", "")
    try:
        return float(txt)
    except ValueError:
        return None


def precios_desde_texto(texto, noches_reserva):
    """De un texto como '$505 USD $455 USD por 1 noche' devuelve
    (precio_por_noche, precio_sin_descuento_por_noche).
    Si el texto dice 'por 2 noches', divide para 2."""
    montos = [texto_a_numero(m) for m in MONTO.findall(texto)]
    montos = [m for m in montos if m]
    if not montos:
        return None, None
    m = N_NOCHES.search(texto)
    n = int(m.group(1)) if m else 1
    if n == 1 and noches_reserva > 1 and "noche" not in texto.lower() and "night" not in texto.lower():
        n = noches_reserva
    pagado = min(montos) / n            # con descuento: el menor es el que se paga
    original = max(montos) / n
    return round(pagado, 2), round(original, 2)


def intentar_fecha(pagina, id_anuncio, check_in, check_out):
    """Un intento con un par de fechas. Devuelve (precio, original, estado, texto)."""
    url = armar_url(id_anuncio, check_in, check_out)
    try:
        pagina.goto(url, timeout=TIMEOUT_CARGA, wait_until="domcontentloaded")
    except PWTimeout:
        return None, None, "timeout_carga", ""

    # Si Airbnb redirige fuera de /rooms/<id>, el anuncio ya no existe
    if f"/rooms/{id_anuncio}" not in pagina.url:
        return None, None, "no_existe", ""

    # Esperar lo que aparezca primero: el panel de reserva o el aviso de anuncio eliminado
    panel_o_eliminado = pagina.locator(SELECTOR_PANEL).or_(pagina.get_by_text(ELIMINADO))
    try:
        panel_o_eliminado.first.wait_for(timeout=TIMEOUT_PRECIO)
    except PWTimeout:
        pass
    if pagina.get_by_text(ELIMINADO).count() > 0:
        return None, None, "no_existe", "Airbnb: página eliminada"

    try:
        pagina.wait_for_selector(SELECTOR_PANEL, timeout=2_000)
    except PWTimeout:
        # Sin panel de reserva: guardar captura para ver qué mostró Airbnb
        os.makedirs(CARPETA_DEBUG, exist_ok=True)
        try:
            pagina.screenshot(path=os.path.join(CARPETA_DEBUG, f"{id_anuncio}.png"))
            texto_pagina = pagina.locator("body").inner_text(timeout=5_000)
        except (PWTimeout, PWError):
            texto_pagina = ""
        if INACTIVO.search(texto_pagina):
            return None, None, "inactivo", INACTIVO.search(texto_pagina).group(0)
        return None, None, "sin_panel", texto_pagina[:150]

    panel = pagina.locator(SELECTOR_PANEL).first

    # El panel aparece antes que el precio: esperar a que haya un "$" seguido de un número
    try:
        panel.locator("text=/\\$\\s?\\d/").first.wait_for(timeout=TIMEOUT_PRECIO)
    except PWTimeout:
        try:
            texto = panel.inner_text(timeout=3_000)
        except PWTimeout:
            texto = ""
        minimo = MINIMO.search(texto)
        if minimo:                                   # "La estadía mínima es de 2 noches"
            return None, None, f"minimo_{minimo.group(1)}", texto
        return None, None, "no_disponible", texto

    noches = noches_entre(check_in, check_out)

    # 1) Versión accesible: el span que dice "$455 USD por 1 noche"
    span = panel.locator("span", has_text=NOCHE).filter(has_text="$")
    try:
        if span.count() > 0:
            texto = span.first.inner_text(timeout=5_000)
            precio, original = precios_desde_texto(texto, noches)
            if precio:
                return precio, original, "ok", texto
    except PWTimeout:
        pass

    # 2) Plan B: la primera línea del panel que tenga $
    try:
        texto = panel.inner_text(timeout=5_000)
    except PWTimeout:
        return None, None, "sin_texto", ""
    lineas_con_precio = [l for l in texto.split("\n") if "$" in l]
    if lineas_con_precio:
        precio, original = precios_desde_texto(" ".join(lineas_con_precio[:2]), noches)
        if precio:
            return precio, original, "ok_planB", texto

    return None, None, "no_disponible", texto


def extraer_precio(pagina, id_anuncio):
    """Prueba FECHAS_A_PROBAR en orden hasta conseguir precio.
    Si Airbnb avisa 'estadía mínima de N noches', a partir de ahí
    reserva N noches desde cada fecha de entrada y divide el total para N."""
    ultimo = (None, None, "no_disponible", "", "")
    noches_minimas = 1
    for check_in, check_out in FECHAS_A_PROBAR:
        # Si ya sabemos el mínimo, alargar la reserva
        if noches_entre(check_in, check_out) < noches_minimas:
            check_out = (date.fromisoformat(check_in) + timedelta(days=noches_minimas)).isoformat()

        precio, original, estado, texto = intentar_fecha(pagina, id_anuncio, check_in, check_out)
        fechas = f"{check_in} a {check_out}"
        if precio:
            return precio, original, estado, texto, fechas

        # Estos no dependen de la fecha: no tiene sentido probar las demás
        if estado in ("no_existe", "inactivo", "sin_panel"):
            return None, None, estado, texto, fechas

        # Aviso de mínimo de noches: reintentar YA la misma entrada con N noches
        if estado.startswith("minimo_"):
            noches_minimas = int(estado.split("_")[1])
            if noches_minimas > MAX_NOCHES:
                return None, None, estado, texto, fechas
            time.sleep(random.uniform(*PAUSA_ENTRE_FECHAS))
            check_out = (date.fromisoformat(check_in) + timedelta(days=noches_minimas)).isoformat()
            precio, original, estado2, texto2 = intentar_fecha(pagina, id_anuncio, check_in, check_out)
            fechas = f"{check_in} a {check_out}"
            if precio:
                return precio, original, estado2, texto2, fechas
            estado, texto = estado2, texto2

        ultimo = (None, None, estado, texto, fechas)
        time.sleep(random.uniform(*PAUSA_ENTRE_FECHAS))
    return ultimo


COLUMNAS_TEXTO = {"id": str, "estado": str, "texto_precio": str,
                  "fechas_usadas": str, "url_hoy": str}


def ruta_parte(inicio, fin):
    return os.path.join(CARPETA_DATA, f"precios_hoy_{inicio}_{fin}.csv")


def cargar_datos(inicio, fin, csv_salida):
    """Si ya hay una corrida previa de este rango, la retoma; si no, parte del CSV limpio."""
    if os.path.exists(csv_salida):
        print(f"Retomando desde {csv_salida}")
        return pd.read_csv(csv_salida, dtype=COLUMNAS_TEXTO)
    df = pd.read_csv(CSV_ENTRADA, dtype={"id": str})
    df["fila_original"] = range(len(df))            # para unir las partes en orden
    df = df.iloc[inicio:fin].copy()
    for col in ["precio_hoy_usd", "precio_sin_descuento_usd", "estado",
                "fechas_usadas", "url_hoy", "texto_precio", "fecha_consulta"]:
        df[col] = pd.NA
    return df


def guardar(df, csv_salida):
    """Guarda el avance. Si el CSV está abierto en Excel, avisa y reintenta."""
    for intento in range(1, 4):
        try:
            df.to_csv(csv_salida, index=False, encoding="utf-8-sig")
            df.to_csv(csv_salida.replace(".csv", "_excel.csv"), sep=";", decimal=",",
                      index=False, encoding="utf-8-sig")
            return
        except PermissionError:
            print(f"   ⚠ No se pudo guardar: ¿{os.path.basename(csv_salida)} está abierto en Excel? "
                  f"Ciérralo. Reintento {intento}/3 en 10 s...")
            time.sleep(10)
    respaldo = csv_salida.replace(".csv", f"_respaldo_{int(time.time())}.csv")
    df.to_csv(respaldo, index=False, encoding="utf-8-sig")
    print(f"   Guardado en respaldo: {respaldo}")


def unir():
    """Junta todas las partes data/precios_hoy_*_*.csv en un solo CSV ordenado."""
    partes = sorted(glob.glob(os.path.join(CARPETA_DATA, "precios_hoy_*_*.csv")))
    partes = [p for p in partes if not p.endswith("_excel.csv")]
    if not partes:
        print("No hay partes para unir en data/")
        return
    df = pd.concat([pd.read_csv(p, dtype=COLUMNAS_TEXTO) for p in partes], ignore_index=True)
    df = df.sort_values("fila_original").drop_duplicates("id", keep="last")
    guardar(df, CSV_UNIDO)
    print(f"Unidas {len(partes)} partes → {len(df)} anuncios → {CSV_UNIDO}")
    for p in partes:
        print("  ·", os.path.basename(p))
    sin_procesar = df["estado"].isna().sum()
    if sin_procesar:
        print(f"⚠ {sin_procesar} anuncios todavía sin procesar")
    print(df["estado"].value_counts(dropna=False).to_string())


def main(inicio, fin):
    csv_salida = ruta_parte(inicio, fin)
    print(f"Rango: filas {inicio} a {fin - 1}  →  {os.path.basename(csv_salida)}")
    df = cargar_datos(inicio, fin, csv_salida)
    pendientes = df.index[df["estado"].isna()]
    if LIMITE_PRUEBA is not None:
        pendientes = pendientes[:LIMITE_PRUEBA]
    print(f"{len(df)} anuncios en total, {len(pendientes)} por procesar")
    if len(pendientes) == 0:
        return

    with sync_playwright() as p:
        navegador = p.chromium.launch(headless=HEADLESS)
        contexto = navegador.new_context(locale="es-EC", viewport={"width": 1366, "height": 900})
        contexto.route(re.compile(r".*\.(png|jpe?g|webp|gif|mp4|avif)(\?.*)?$"),
                       lambda ruta: ruta.abort())
        pagina = contexto.new_page()

        try:
            for n, i in enumerate(pendientes, start=1):
                id_anuncio = df.at[i, "id"]
                try:
                    precio, original, estado, texto, fechas = extraer_precio(pagina, id_anuncio)
                except PWError as e:
                    if "closed" in str(e).lower():
                        print("\n⚠ Se cerró el navegador. Guardando y saliendo "
                              "(vuelve a correrlo para continuar).")
                        break
                    precio, original, estado, texto, fechas = None, None, "error", str(e)[:150], ""

                df.at[i, "precio_hoy_usd"] = precio
                df.at[i, "precio_sin_descuento_usd"] = original
                df.at[i, "estado"] = estado
                df.at[i, "fechas_usadas"] = fechas
                if fechas:
                    ci, co = fechas.split(" a ")
                    df.at[i, "url_hoy"] = armar_url(id_anuncio, ci, co)
                df.at[i, "texto_precio"] = texto.replace("\n", " ")[:150]
                df.at[i, "fecha_consulta"] = time.strftime("%Y-%m-%d %H:%M")

                print(f"[{n}/{len(pendientes)}] {id_anuncio:>20}  {estado:<14} "
                      f"{precio if precio else '-':>8}  {fechas}")

                if n % GUARDAR_CADA == 0:
                    guardar(df, csv_salida)
                    print("   (guardado)")

                time.sleep(random.uniform(PAUSA_MIN, PAUSA_MAX))
        except KeyboardInterrupt:
            print("\nInterrumpido: guardando lo avanzado...")
        finally:
            guardar(df, csv_salida)
            try:
                navegador.close()
            except PWError:
                pass                      

    print("\nResumen de estados:")
    print(df["estado"].value_counts(dropna=False).to_string())
    print(f"\n{df['precio_hoy_usd'].notna().sum()} anuncios con precio → {csv_salida}")


if __name__ == "__main__":
    args = sys.argv[1:]
    if args and args[0] == "unir":
        unir()
    elif len(args) == 2:
        main(int(args[0]), int(args[1]))
    else:
        main(INICIO, FIN)
