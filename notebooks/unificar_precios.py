"""Une el inventario de Fair Lodging con los lotes de cotizaciones en USD."""
import argparse
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pandas as pd

LOTES = ["0_177", "178_270", "271_315", "316_355"]
CAMPOS = [
    "id", "fila_original", "precio_hoy_usd", "precio_sin_descuento_usd",
    "estado", "fechas_usadas", "url_hoy", "texto_precio", "fecha_consulta",
]

def unificar(datos: Path) -> pd.DataFrame:
    base = pd.read_csv(datos / "airbnb_latam_limpio.csv", dtype={"id": "string"})
    base = base.rename(columns={
        "price": "price_original",
        "estado_precio": "estado_precio_original",
        "observacion_precio": "observacion_precio_original",
    })
    capturas = []
    for lote in LOTES:
        archivo = f"precios_hoy_{lote}.csv"
        bloque = pd.read_csv(datos / archivo, dtype={"id": "string"}, usecols=CAMPOS)
        capturas.append(bloque.assign(archivo_captura=archivo))
    cotizaciones = pd.concat(capturas, ignore_index=True)
    for tabla in (base, cotizaciones):
        if tabla["id"].isna().any() or tabla["id"].duplicated().any():
            raise ValueError("Hay IDs faltantes o repetidos. Revisa la base y los lotes.")
    if not cotizaciones["id"].isin(base["id"]).all():
        raise ValueError("Hay cotizaciones con IDs ausentes del inventario.")
    df = base.merge(cotizaciones, on="id", how="left", validate="one_to_one")
    df["estado"] = df["estado"].fillna("sin_captura")
    df = df.rename(columns={"estado": "estado_captura"})
    df["fecha_consulta"] = pd.to_datetime(df["fecha_consulta"], errors="raise")
    fechas = df["fechas_usadas"].str.extract(r"^(\d{4}-\d{2}-\d{2})\s+a\s+(\d{4}-\d{2}-\d{2})$")
    df["fecha_entrada"] = pd.to_datetime(fechas[0])
    df["fecha_salida"] = pd.to_datetime(fechas[1])
    df["noches_cotizadas"] = (df["fecha_salida"] - df["fecha_entrada"]).dt.days.astype("Int64")
    df["fecha_consulta"] = df["fecha_consulta"].dt.strftime("%Y-%m-%d %H:%M")

    texto = df["texto_precio"].str.extract(r"\$([\d,.]+)\s*USD\s+por\s+(\d+)\s+noches?", flags=2)
    total = pd.to_numeric(texto[0].str.replace(",", "", regex=False), errors="coerce")
    noches_texto = pd.to_numeric(texto[1], errors="coerce")
    precio = pd.to_numeric(df["precio_hoy_usd"], errors="coerce")
    ok = df["estado_captura"].eq("ok")
    valido = (
        ok & df["fecha_consulta"].notna() & df["noches_cotizadas"].gt(0)
        & noches_texto.eq(df["noches_cotizadas"]) & precio.gt(0)
        & (total.div(noches_texto).sub(precio).abs().le(0.0050001))
    ).fillna(False)
    df["precio_usd_por_noche"] = precio.where(valido)
    df["apto_analisis_usd"] = valido
    df["adultos_consulta"] = df["url_hoy"].dropna().map(
        lambda url: parse_qs(urlparse(url).query).get("adults", [None])[0]
    ).astype("Int64")
    return df

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--datos", type=Path, default=Path("data"))
    parser.add_argument("--salida", type=Path)
    args = parser.parse_args()
    salida = args.salida or args.datos / "airbnb_latam_unificado.csv"
    df = unificar(args.datos)
    df.to_csv(salida, index=False, encoding="utf-8-sig")
    print(df["estado_captura"].value_counts().to_string())
    print("Cotizaciones USD por noche verificadas:", df["apto_analisis_usd"].sum())
    print("Anuncios sin captura:", df.loc[df["estado_captura"].eq("sin_captura"), "id"].tolist())
    print("Archivo:", salida)

if __name__ == "__main__":
    main()
