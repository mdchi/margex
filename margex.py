#!/usr/bin/env python3
"""
Bot de Trading Automático Visual para Margex (BTCUSD) - Apertura NY (10:30 AM ART)
Navegador: Navegador Predeterminado del Sistema (NO usa Selenium)
Automatización: PyAutoGUI + Webbrowser

Parámetros de Operación:
- Activo: BTCUSD en Margex
- Modo de Operación: LIMIT
- Tipo de Margen: ISOLATED (Aislado) @ 60x
- Tamaño de Orden: $60 USD
- Stop Loss: DESACTIVADO (Sin Stop Loss)
- Días de Operación: Lunes a Viernes (Excluye Sábados y Domingos)

Estrategia de Operación:
- Si la vela de 1min de la apertura de la bolsa de New York cierra AL ALZA:
  Hacer un SHORT en la 1° Resistencia calculada en velas de 5min, y el TP en el 1° Soporte en velas de 5min.
- Si la vela de 1min de la apertura de la bolsa de New York cierra A LA BAJA:
  Hacer un LONG en el 1° Soporte calculado en velas de 5min, y el TP en la 1° Resistencia en velas de 5min.
"""

import os
import sys
import time
import json
import argparse
import logging
import webbrowser
import pyperclip
import pyautogui
from datetime import datetime, timezone, timedelta
import urllib.request
import urllib.parse
import urllib.error

# Configuración de PyAutoGUI para pausas suaves de seguridad
pyautogui.FAILSAFE = True
pyautogui.PAUSE = 0.5

# Asegurar codificación UTF-8 en la consola de Windows
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding='utf-8')
        sys.stderr.reconfigure(encoding='utf-8')
    except AttributeError:
        pass


class SafeStreamHandler(logging.StreamHandler):
    """StreamHandler que reemplaza caracteres no imprimibles si falla el encoding."""
    def emit(self, record):
        try:
            super().emit(record)
        except UnicodeEncodeError:
            msg = self.format(record)
            safe_msg = msg.encode(sys.stdout.encoding or 'ascii', errors='replace').decode(sys.stdout.encoding or 'ascii')
            self.stream.write(safe_msg + self.terminator)
            self.flush()


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        SafeStreamHandler(sys.stdout),
        logging.FileHandler("margex_bot.log", encoding="utf-8")
    ]
)
logger = logging.getLogger("MargexBot")


def load_env_file(filepath=".env"):
    """Carga variables de entorno desde archivo .env local si existe."""
    if os.path.exists(filepath):
        with open(filepath, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    key, value = line.split("=", 1)
                    os.environ.setdefault(key.strip(), value.strip().strip("'\""))


load_env_file()

# Configuración por defecto
SYMBOL = os.getenv("SYMBOL", "BTCUSD")
ORDER_MODE = os.getenv("ORDER_MODE", "LIMIT").upper()      # Modo de Operación: LIMIT
ORDER_SIZE_USD = float(os.getenv("ORDER_SIZE_USD", "60"))  # $60 USD
LEVERAGE = int(os.getenv("LEVERAGE", "60"))                 # 60x
MARGIN_TYPE = os.getenv("MARGIN_TYPE", "ISOLATED").upper()  # ISOLATED
S_R_METHOD = os.getenv("S_R_METHOD", "pivot").lower()       # 'pivot' o 'candle'
MARGEX_TRADE_URL = "https://margex.com/app/trade?label=BTCUSD"

# Zona Horaria de Buenos Aires (UTC-3)
ART_TZ = timezone(timedelta(hours=-3))
DIAS_SEMANA = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]


def get_next_ny_open_art(now_art: datetime = None) -> tuple[datetime, str]:
    """Calcula la fecha y hora de la próxima apertura de New York a las 10:30:45 AM ART (Lunes-Viernes)."""
    if now_art is None:
        now_art = datetime.now(timezone.utc).astimezone(ART_TZ)

    target_date = now_art.date()

    if now_art.weekday() < 5 and now_art.time() >= datetime.strptime("10:30:46", "%H:%M:%S").time():
        target_date += timedelta(days=1)

    while target_date.weekday() >= 5:  # 5 = Sábado, 6 = Domingo
        target_date += timedelta(days=1)

    target_dt = datetime.combine(
        target_date,
        datetime.strptime("10:30:45", "%H:%M:%S").time()
    ).replace(tzinfo=ART_TZ)

    time_diff = target_dt - now_art
    total_seconds = int(time_diff.total_seconds())

    if total_seconds < 0:
        total_seconds = 0

    dias = total_seconds // 86400
    horas = (total_seconds % 86400) // 3600
    minutos = (total_seconds % 3600) // 60
    segundos = total_seconds % 60

    parts = []
    if dias > 0:
        parts.append(f"{dias}d")
    if horas > 0 or dias > 0:
        parts.append(f"{horas}h")
    parts.append(f"{minutos}m")
    parts.append(f"{segundos}s")

    countdown_str = " ".join(parts)
    return target_dt, countdown_str


def log_operation_to_txt(trade_action: str, entry_price: float, exit_price: float, sl_price: float = 0.0, dt_art: datetime = None, filename: str = "margex.txt"):
    """Guarda un registro detallado de cada operación (fecha, hora, tipo, precio de entrada, TP y SL) en margex.txt."""
    if dt_art is None:
        dt_art = datetime.now(timezone.utc).astimezone(ART_TZ)

    fecha_str = dt_art.strftime("%Y-%m-%d")
    hora_str = dt_art.strftime("%H:%M:%S ART")

    line = f"Fecha: {fecha_str} | Hora: {hora_str} | Tipo: {trade_action:<5} | Precio Entrada: ${entry_price:.2f} | Take Profit: ${exit_price:.2f} | Stop Loss: ${sl_price:.2f}\n"

    try:
        base_dir = os.path.dirname(os.path.abspath(__file__))
        full_path = os.path.join(base_dir, filename)
        file_exists = os.path.exists(full_path)

        with open(full_path, "a", encoding="utf-8") as f:
            if not file_exists:
                f.write("====================================================================================================\n")
                f.write("📜 REGISTRO DE OPERACIONES MARGEX BOT\n")
                f.write("====================================================================================================\n")
            f.write(line)
        logger.info(f"📄 Operación registrada exitosamente en {filename}")
    except Exception as e:
        logger.error(f"❌ Error al guardar en {filename}: {e}")


def single_line_wait(seconds: int, prefix: str = "⏳ Esperando"):
    """
    Imprime en pantalla una sola línea que se actualiza in situ (\r) durante un periodo de tiempo.
    """
    for remaining in range(seconds, 0, -1):
        m, s = divmod(remaining, 60)
        h, m = divmod(m, 60)
        if h > 0:
            time_str = f"{h:02d}h {m:02d}m {s:02d}s"
        elif m > 0:
            time_str = f"{m:02d}m {s:02d}s"
        else:
            time_str = f"{s:02d}s"

        line_text = f"\r{prefix}: {time_str}   "
        try:
            sys.stdout.write(line_text)
            sys.stdout.flush()
        except Exception:
            pass
        time.sleep(1)

    try:
        sys.stdout.write("\r" + " " * 95 + "\r")
        sys.stdout.flush()
    except Exception:
        pass


def print_detailed_description():
    """Muestra la descripción detallada del bot en la consola al iniciar."""
    now_art = datetime.now(timezone.utc).astimezone(ART_TZ)
    next_run_dt, countdown = get_next_ny_open_art(now_art)
    nombre_dia_actual = DIAS_SEMANA[now_art.weekday()]
    nombre_dia_proximo = DIAS_SEMANA[next_run_dt.weekday()]

    desc = f"""Descripcion:
Objetivo: operar la apertura de wall street new york 10:30 hs horario Buenos Aires
Url: https://margex.com/app/trade?label=BTCUSD en el Navegador Predeterminado del Sistema
Motor visual: libreria PyAutoGUI utilizando Reconocimiento de imágenes PNG
Vela de apertura: vela de 1min de la apertura de la bolsa de new york
Metodo soporte resistencia: velas de 5min puntos pivotes clasicos

Parametros preconfigurados:
Modo de operacion: Limit
Margen apalancamiento: Isolated aislado 60x
Tamaño de la orden: 60 usd

Estrategia de operacion:
Si la vela de 1min de la apertura es una vela verde: 
1) clic en el centro del cuadro de limitprice.png que esta en el cuadrante izquierdo de la pantalla
2) borrar numero con backspace y colocar numero primera resistencia calculada en velas de 5min sin decimales
3) clic short.png en el cuadrante izquierdo
4) clic activeorders.png en cuadrante izquierdo inferior de la pantalla
5) clic add.png en el cuadrante izquiero inferior de la pantalla
6) clic settakeprofit.png en cuadrante izquierdo inferior de la pantalla
7) clic en centro del cuadro de price.png en zona central de la pantalla
8) colocar numero primer soporte calculada en velas de 5min sin decimales
9) clic confirm.png y luego presionar tecla esc
10) clic sl.png en el cuadrante izquierdo inferior
11) clic en centro del cuadro de price.png en zona central de la pantalla
12) colocar numero primera resistencia +300 calculada en velas de 5min sin decimales
13) clic confirm.png y luego presionar tecla esc
14) esperar 30 min y cerrar el navegador

Si la vela de 1min de apertura es una vela roja: 
1) clic en el centro del cuadro de limitprice.png que esta en el cuadrante izquierdo de la pantalla
2) borrar numero con backspace y colocar numero primer soporte calculado en velas de 5min sin decimales
3) clic long.png en el cuadrante izquierdo
4) clic activeorders.png en cuadrante izquierdo inferior de la pantalla
5) clic add.png en el cuadrante izquiero inferior de la pantalla
6) clic settakeprofit.png en cuadrante izquierdo inferior de la pantalla
7) clic en centro del cuadro de price.png en zona central de la pantalla
8) colocar numero primera resistencia calculada en velas de 5min sin decimales
9) clic confirm.png y luego presionar tecla esc
10) clic sl.png en el cuadrante izquierdo inferior
11) clic en centro del cuadro de price.png en zona central de la pantalla
12) colocar numero primer soporte -300 calculada en velas de 5min sin decimales
13) clic confirm.png y luego presionar tecla esc
14) esperar 30 min y cerrar el navegador

Estrategia de operacion test:
1) abrir navegador
2) simular como si la vela actual fuera de la vela de apertura

Calendario:
Sabados y domingos omitido: mercado cerrado
Dia y fecha actual: {nombre_dia_actual} {now_art.strftime('%Y-%m-%d %H:%M:%S ART')}
Proxima apertura: {nombre_dia_proximo} {next_run_dt.strftime('%Y-%m-%d %H:%M:%S ART')}
Tiempo restante: {countdown}
"""
    print(desc)


class MarketDataFetcher:
    """Obtiene velas OHLCV de 1m y 5m en tiempo real."""

    @staticmethod
    def get_candles(symbol: str = "BTCUSD", timeframe: str = "1m", limit: int = 30) -> list:
        """Obtiene velas del periodo especificado ('1m' o '5m') de fuentes de alta liquidez."""
        binance_interval = "1m" if timeframe == "1m" else "5m"
        bybit_interval = "1" if timeframe == "1m" else "5"

        url = f"https://api.binance.com/api/v3/klines?symbol=BTCUSDT&interval={binance_interval}&limit={limit}"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=5) as response:
                data = json.loads(response.read().decode('utf-8'))
                candles = []
                for item in data:
                    open_ts = int(item[0]) / 1000.0
                    dt = datetime.fromtimestamp(open_ts, tz=timezone.utc).astimezone(ART_TZ)
                    candles.append({
                        "timestamp_raw": item[0],
                        "datetime_art": dt,
                        "open": float(item[1]),
                        "high": float(item[2]),
                        "low": float(item[3]),
                        "close": float(item[4]),
                        "volume": float(item[5])
                    })
                return candles
        except Exception as e:
            logger.warning(f"No se pudo consultar Binance API ({timeframe}): {e}. Probando Bybit...")

        url = f"https://api.bybit.com/v5/market/kline?category=linear&symbol=BTCUSDT&interval={bybit_interval}&limit={limit}"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=5) as response:
                res = json.loads(response.read().decode('utf-8'))
                list_data = res.get("result", {}).get("list", [])
                candles = []
                for item in reversed(list_data):
                    open_ts = int(item[0]) / 1000.0
                    dt = datetime.fromtimestamp(open_ts, tz=timezone.utc).astimezone(ART_TZ)
                    candles.append({
                        "timestamp_raw": item[0],
                        "datetime_art": dt,
                        "open": float(item[1]),
                        "high": float(item[2]),
                        "low": float(item[3]),
                        "close": float(item[4]),
                        "volume": float(item[5])
                    })
                return candles
        except Exception as e:
            logger.error(f"Error al obtener velas de {timeframe}: {e}")
            return []


class PyAutoGUIAutomationEngine:
    """Motor de automatización visual mediante PyAutoGUI + Reconocimiento de Imágenes PNG."""

    @classmethod
    def get_left_quadrant_region(cls):
        """Calcula el cuadrante izquierdo de la pantalla (left, top, width, height)."""
        try:
            sw, sh = pyautogui.size()
            return (0, 0, int(sw * 0.50), sh)
        except Exception:
            return None

    @classmethod
    def get_bottom_left_region(cls):
        """Calcula el cuadrante izquierdo inferior de la pantalla (left, top, width, height)."""
        try:
            sw, sh = pyautogui.size()
            return (0, int(sh * 0.40), int(sw * 0.50), int(sh * 0.60))
        except Exception:
            return None

    @classmethod
    def get_bottom_right_region(cls):
        """Calcula el cuadrante derecho inferior de la pantalla (left, top, width, height)."""
        try:
            sw, sh = pyautogui.size()
            return (int(sw * 0.40), int(sh * 0.40), int(sw * 0.60), int(sh * 0.60))
        except Exception:
            return None

    @classmethod
    def get_center_region(cls):
        """Calcula la zona central de la pantalla (left, top, width, height)."""
        try:
            sw, sh = pyautogui.size()
            return (int(sw * 0.25), int(sh * 0.25), int(sw * 0.50), int(sh * 0.50))
        except Exception:
            return None

    @classmethod
    def clear_and_type_number(cls, number_val, description: str):
        """Borra la entrada existente con backspace e ingresa el número sin decimales."""
        num_str = str(int(round(number_val)))
        logger.info(f"   ⌨️ Escribiendo valor {num_str} ({description})...")
        pyautogui.hotkey('ctrl', 'a')
        time.sleep(0.1)
        pyautogui.press('backspace')
        time.sleep(0.1)
        for _ in range(10):
            pyautogui.press('backspace')
        time.sleep(0.1)
        pyautogui.write(num_str, interval=0.05)
        time.sleep(0.3)

    @classmethod
    def find_and_click_image(cls, image_names, description: str, timeout: float = 8.0, confidence: float = 0.8, click: bool = True, wait_after: float = 0.5, region: tuple = None):
        """
        Busca una imagen en pantalla por nombre de archivo (soporta listas)
        usando pyautogui.locateCenterOnScreen y hace clic si corresponde.
        Si se pasa region, primero busca en esa zona de la pantalla y luego hace fallback a toda la pantalla.
        """
        if isinstance(image_names, str):
            image_names = [image_names]

        start_time = time.time()
        base_dir = os.path.dirname(os.path.abspath(__file__))

        reg_info = f" (Región prioritaria={region})" if region else ""
        logger.info(f"🔍 Buscando elemento UI: '{description}' ({', '.join(image_names)}){reg_info}...")

        # Probar con confianza primaria y secundaria
        confidences = [confidence, max(0.6, confidence - 0.1)]
        regions_to_try = [region, None] if region is not None else [None]

        while time.time() - start_time < timeout:
            for reg in regions_to_try:
                for conf in confidences:
                    for img_name in image_names:
                        full_path = os.path.join(base_dir, img_name)
                        search_path = full_path if os.path.exists(full_path) else img_name
                        if not os.path.exists(search_path):
                            continue
                        try:
                            location = pyautogui.locateCenterOnScreen(search_path, confidence=conf, region=reg)
                            if location is not None:
                                logger.info(f"   ✅ '{description}' encontrado en X={location.x}, Y={location.y} [Confianza={conf:.2f}].")
                                if click:
                                    pyautogui.click(location.x, location.y)
                                    time.sleep(wait_after)
                                return location
                        except Exception:
                            pass
            time.sleep(0.4)

        logger.warning(f"   ⚠️ No se pudo localizar en pantalla la imagen para '{description}' tras {timeout}s.")
        return None

    @classmethod
    def click_until_disappears(cls, image_names, description: str, max_clicks: int = 15, timeout_per_check: float = 2.0, confidence: float = 0.8, wait_between_clicks: float = 0.5, region: tuple = None):
        """
        Busca una imagen en pantalla y hace clic repetidamente hasta que deje de estar visible (se cierre).
        """
        if isinstance(image_names, str):
            image_names = [image_names]

        logger.info(f"🔄 Buscando y haciendo clic repetidamente en '{description}' ({', '.join(image_names)}) hasta que se cierre...")

        clicks_done = 0
        while clicks_done < max_clicks:
            loc = cls.find_and_click_image(
                image_names,
                description=f"{description} (clic {clicks_done + 1})",
                timeout=timeout_per_check,
                confidence=confidence,
                click=True,
                wait_after=wait_between_clicks,
                region=region
            )
            if loc is None:
                if clicks_done > 0:
                    logger.info(f"   ✅ '{description}' ya no está visible en pantalla (se cerró exitosamente tras {clicks_done} clic(s)).")
                else:
                    logger.warning(f"   ⚠️ No se encontró '{description}' en pantalla.")
                return True
            clicks_done += 1

        logger.warning(f"   ⚠️ Se alcanzó el límite máximo de {max_clicks} clics para '{description}'.")
        return False

    @classmethod
    def execute_visual_trade(cls, trade_action: str, entry_price: float = 0.0, tp_price: float = 0.0, sl_price: float = 0.0, amount_usd: float = 60.0, test_mode: bool = False, browser_already_open: bool = False):
        """Abre la plataforma en el navegador (si no se abrió previamente) y ejecuta la secuencia visual de 14 pasos con PyAutoGUI."""
        if not browser_already_open:
            logger.info(f"🌐 Abriendo {MARGEX_TRADE_URL} en el navegador predeterminado...")
            webbrowser.open(MARGEX_TRADE_URL)
            logger.info("⏳ Esperando 5 segundos para que la página de Margex cargue completamente...")
            single_line_wait(5, prefix="⏳ Carga de página Margex")

        limit_price_int = int(round(entry_price))
        tp_price_int = int(round(tp_price))
        sl_price_int = int(round(sl_price))

        logger.info("⚡ EJECUTANDO AUTOMATIZACIÓN DE PANTALLA CON RECONOCIMIENTO DE IMÁGENES (14 PASOS):")
        logger.info(f"   • Operación       : {trade_action}")
        logger.info(f"   • Precio Limit    : ${limit_price_int}")
        logger.info(f"   • Take Profit     : ${tp_price_int}")
        logger.info(f"   • Stop Loss       : ${sl_price_int}")

        old_failsafe = pyautogui.FAILSAFE
        try:
            pyautogui.FAILSAFE = True
            region_left = cls.get_left_quadrant_region()
            region_bottom_left = cls.get_bottom_left_region()
            region_center = cls.get_center_region()

            # 1) Clic en el centro del cuadro de limitprice.png que está en el cuadrante izquierdo de la pantalla
            cls.find_and_click_image(
                ['limitprice.png'],
                description="Paso 1: Clic en limitprice.png [Cuadrante Izquierdo]",
                timeout=10.0,
                confidence=0.8,
                region=region_left
            )

            # 2) Borrar número con backspace y colocar número primera resistencia / soporte sin decimales
            logger.info(f"Paso 2: Borrando e ingresando precio limit sin decimales (${limit_price_int})...")
            cls.clear_and_type_number(limit_price_int, "Precio Limit")

            # 3) Clic short.png o long.png
            if trade_action == "SHORT":
                cls.find_and_click_image(
                    ['short.png', '1short.png'],
                    description="Paso 3: Clic en short.png",
                    timeout=8.0,
                    confidence=0.8,
                    region=region_left
                )
            else:
                cls.find_and_click_image(
                    ['long.png', '1long.png'],
                    description="Paso 3: Clic en long.png",
                    timeout=8.0,
                    confidence=0.8,
                    region=region_left
                )

            # 4) Clic activeorders.png en cuadrante izquierdo inferior de la pantalla
            cls.find_and_click_image(
                ['activeorders.png'],
                description="Paso 4: Clic en activeorders.png [Cuadrante Izquierdo Inferior]",
                timeout=8.0,
                confidence=0.8,
                region=region_bottom_left
            )

            # 5) Clic add.png en el cuadrante izquierdo inferior de la pantalla
            cls.find_and_click_image(
                ['add.png'],
                description="Paso 5: Clic en add.png [Cuadrante Izquierdo Inferior]",
                timeout=8.0,
                confidence=0.8,
                region=region_bottom_left
            )

            # 6) Clic settakeprofit.png en cuadrante izquierdo inferior de la pantalla
            cls.find_and_click_image(
                ['settakeprofit.png'],
                description="Paso 6: Clic en settakeprofit.png [Cuadrante Izquierdo Inferior]",
                timeout=8.0,
                confidence=0.8,
                region=region_bottom_left
            )

            # 7) Clic en centro del cuadro de price.png en zona central de la pantalla
            cls.find_and_click_image(
                ['price.png'],
                description="Paso 7: Clic en price.png [Zona Central]",
                timeout=8.0,
                confidence=0.8,
                region=region_center
            )

            # 8) Colocar número primer soporte / resistencia sin decimales
            logger.info(f"Paso 8: Borrando e ingresando precio Take Profit sin decimales (${tp_price_int})...")
            cls.clear_and_type_number(tp_price_int, "Precio Take Profit")

            # 9) Clic confirm.png y luego presionar tecla esc
            cls.find_and_click_image(
                ['confirm.png', '3limitconfirm.png'],
                description="Paso 9: Clic en confirm.png [Zona Central]",
                timeout=8.0,
                confidence=0.8,
                region=region_center
            )
            logger.info("Paso 9 (cont): Presionando tecla ESC...")
            pyautogui.press('esc')
            time.sleep(0.5)

            # 10) Clic sl.png en el cuadrante izquierdo inferior
            cls.find_and_click_image(
                ['sl.png'],
                description="Paso 10: Clic en sl.png [Cuadrante Izquierdo Inferior]",
                timeout=8.0,
                confidence=0.8,
                region=region_bottom_left
            )

            # 11) Clic en centro del cuadro de price.png en zona central de la pantalla
            cls.find_and_click_image(
                ['price.png'],
                description="Paso 11: Clic en price.png [Zona Central]",
                timeout=8.0,
                confidence=0.8,
                region=region_center
            )

            # 12) Colocar número R1 + 300 o S1 - 300 calculada en velas de 5min sin decimales
            logger.info(f"Paso 12: Borrando e ingresando precio Stop Loss sin decimales (${sl_price_int})...")
            cls.clear_and_type_number(sl_price_int, "Precio Stop Loss")

            # 13) Clic confirm.png y luego presionar tecla esc
            cls.find_and_click_image(
                ['confirm.png', '3limitconfirm.png'],
                description="Paso 13: Clic en confirm.png [Zona Central]",
                timeout=8.0,
                confidence=0.8,
                region=region_center
            )
            logger.info("Paso 13 (cont): Presionando tecla ESC...")
            pyautogui.press('esc')
            time.sleep(0.5)

            # 14) Esperar 30 min y cerrar el navegador
            logger.info("Paso 14: Esperando 30 minutos (1800 segundos) antes de cerrar el navegador...")
            single_line_wait(1800, prefix="⏳ Cerrando navegador en")

            logger.info("🔒 Cerrando navegador (Ctrl+W)...")
            pyautogui.hotkey('ctrl', 'w')
            time.sleep(0.5)

        except Exception as e:
            logger.error(f"❌ Error durante la automatización visual PyAutoGUI: {e}")
        finally:
            pyautogui.FAILSAFE = old_failsafe

        ficha = f"""
===========================================================================
🚀 EJECUCIÓN VISUAL COMPLETADA (14 PASOS DE AUTOGUI)
===========================================================================
1. Paso 1: Clic limitprice.png (Cuadrante Izquierdo)
2. Paso 2: Borrar con backspace e ingresar Precio Limit (${limit_price_int})
3. Paso 3: Clic {'short.png' if trade_action == 'SHORT' else 'long.png'}
4. Paso 4: Clic activeorders.png (Cuadrante Izquierdo Inferior)
5. Paso 5: Clic add.png (Cuadrante Izquierdo Inferior)
6. Paso 6: Clic settakeprofit.png (Cuadrante Izquierdo Inferior)
7. Paso 7: Clic price.png (Zona Central)
8. Paso 8: Ingresar Precio Take Profit (${tp_price_int})
9. Paso 9: Clic confirm.png (Zona Central) + tecla ESC
10. Paso 10: Clic sl.png (Cuadrante Izquierdo Inferior)
11. Paso 11: Clic price.png (Zona Central)
12. Paso 12: Ingresar Precio Stop Loss (${sl_price_int})
13. Paso 13: Clic confirm.png (Zona Central) + tecla ESC
14. Paso 14: Espera 30min (1800s) y cierre del navegador (Ctrl+W)
===========================================================================
💡 Estado: Secuencia visual finalizada exitosamente.
===========================================================================
"""
        logger.info(ficha)


class TradingStrategyEngine:
    """Motor de Estrategia para Apertura de NY 10:30 ART (S/R 5m)."""

    def __init__(self, sr_method: str = "pivot"):
        self.sr_method = sr_method

    def calculate_levels_5m(self, candle_5m: dict):
        """Calcula S1 y R1 utilizando la vela de 5 minutos."""
        high_p = candle_5m["high"]
        low_p = candle_5m["low"]
        close_p = candle_5m["close"]

        if self.sr_method == "pivot":
            pivot = (high_p + low_p + close_p) / 3.0
            r1 = (2.0 * pivot) - low_p
            s1 = (2.0 * pivot) - high_p
        else:
            r1 = high_p
            s1 = low_p
            pivot = (high_p + low_p) / 2.0

        return {"pivot": pivot, "R1": r1, "S1": s1}

    def evaluate_and_automate(self, candle_1m: dict, candle_5m: dict, test_mode: bool = False, browser_already_open: bool = False):
        """Analiza la vela de 10:30 ART y dispara la automatización visual en pantalla."""
        open_1m = candle_1m["open"]
        close_1m = candle_1m["close"]
        dt_1m = candle_1m["datetime_art"]
        dt_5m = candle_5m["datetime_art"]

        logger.info("=" * 75)
        logger.info(f"📊 VELA 1m ({dt_1m.strftime('%Y-%m-%d %H:%M:%S ART')})")
        logger.info(f"   • Open 1m : ${open_1m:.2f} | Close 1m: ${close_1m:.2f}")
        logger.info(f"📊 VELA 5m ({dt_5m.strftime('%H:%M:%S ART')})")
        logger.info(f"   • High 5m : ${candle_5m['high']:.2f} | Low 5m: ${candle_5m['low']:.2f} | Close 5m: ${candle_5m['close']:.2f}")

        levels = self.calculate_levels_5m(candle_5m)
        r1 = levels["R1"]
        s1 = levels["S1"]
        logger.info(f"   📌 R1 (5m) : ${r1:.2f}")
        logger.info(f"   📌 S1 (5m) : ${s1:.2f}")

        if close_1m >= open_1m:
            direction = "BULLISH / VERDE (📈)"
            trade_action = "SHORT"
            entry_price = r1
            tp_price = s1
            sl_price = r1 + 300.0
        else:
            direction = "BEARISH / ROJA (📉)"
            trade_action = "LONG"
            entry_price = s1
            tp_price = r1
            sl_price = s1 - 300.0

        logger.info(f"💡 Estado de Vela 1m: {direction}")
        logger.info(f"   🎯 Stop Loss calculado: ${sl_price:.2f}")

        # Registrar el detalle de la operación en margex.txt
        log_operation_to_txt(trade_action, entry_price, tp_price, sl_price, dt_1m)

        logger.info(f"🎯 Disparando automatización visual en el navegador...")
        PyAutoGUIAutomationEngine.execute_visual_trade(trade_action, entry_price, tp_price, sl_price, ORDER_SIZE_USD, test_mode=test_mode, browser_already_open=browser_already_open)


def run_strategy_execution(engine: TradingStrategyEngine, test_mode: bool = False):
    """Obtiene velas 1m y 5m y ejecuta la automatización."""
    target_1m = None
    target_5m = None

    if test_mode:
        logger.info(f"🌐 [ESTRATEGIA TEST - PASO 1] Abriendo {MARGEX_TRADE_URL} en el navegador predeterminado...")
        webbrowser.open(MARGEX_TRADE_URL)
        single_line_wait(5, prefix="⏳ Carga inicial de página Margex")

        logger.info("🔍 [ESTRATEGIA TEST - PASO 2] Obteniendo la vela de 1m actual para simular la vela de apertura...")
        candles_1m = MarketDataFetcher.get_candles(SYMBOL, timeframe="1m", limit=30)
        candles_5m = MarketDataFetcher.get_candles(SYMBOL, timeframe="5m", limit=10)

        if not candles_1m or not candles_5m:
            logger.error("No se pudieron obtener velas del mercado.")
            return

        target_1m = candles_1m[-1]
        target_5m = candles_5m[-1]
        logger.info(f"[SIMULACIÓN APERTURA TEST] Vela 1m actual: {target_1m['datetime_art'].strftime('%H:%M:%S ART')} (Open=${target_1m['open']:.2f}, Close=${target_1m['close']:.2f})")
        
        engine.evaluate_and_automate(target_1m, target_5m, test_mode=test_mode, browser_already_open=True)
        return
    else:
        logger.info("🔍 Buscando velas 1m y 5m...")
        candles_1m = MarketDataFetcher.get_candles(SYMBOL, timeframe="1m", limit=30)
        candles_5m = MarketDataFetcher.get_candles(SYMBOL, timeframe="5m", limit=10)

        if not candles_1m or not candles_5m:
            logger.error("No se pudieron obtener velas del mercado.")
            return

        for c in reversed(candles_1m):
            dt = c["datetime_art"]
            if dt.hour == 10 and dt.minute == 30:
                target_1m = c
                break

        for c in reversed(candles_5m):
            dt = c["datetime_art"]
            if dt.hour == 10 and dt.minute in [25, 30]:
                target_5m = c
                break

        if not target_5m:
            target_5m = candles_5m[-1]

    if not target_1m:
        logger.warning("No se encontró la vela 1m objetivo.")
        return

    engine.evaluate_and_automate(target_1m, target_5m, test_mode=test_mode)


def main():
    parser = argparse.ArgumentParser(description="Bot Margex 10:30 ART NY Open Visual Automation Strategy")
    parser.add_argument("--test", action="store_true", help="Ejecuta la automatización visual inmediatamente con las velas recientes")
    parser.add_argument("--once", action="store_true", help="Espera a la próxima vela de 10:30 ART, ejecuta y finaliza")
    args = parser.parse_args()

    print_detailed_description()

    engine = TradingStrategyEngine(sr_method=S_R_METHOD)

    if args.test:
        run_strategy_execution(engine, test_mode=True)
        return

    last_executed_day = None

    logger.info("⏳ Iniciando monitoreo y contador regresivo en tiempo real para la próxima ejecución...")

    while True:
        now_art = datetime.now(timezone.utc).astimezone(ART_TZ)
        today_date = now_art.date()
        is_weekend = now_art.weekday() >= 5  # 5 = Sábado, 6 = Domingo

        next_ny_open, countdown_str = get_next_ny_open_art(now_art)

        if is_weekend:
            status_line = f"\r💤 Fin de semana ({DIAS_SEMANA[now_art.weekday()]}). Mercados cerrados. Próxima apertura: {DIAS_SEMANA[next_ny_open.weekday()]} {next_ny_open.strftime('%Y-%m-%d 10:30 ART')} | Faltan: {countdown_str}   "
            try:
                sys.stdout.write(status_line)
                sys.stdout.flush()
            except Exception:
                pass
            time.sleep(1)
            continue

        if now_art.hour == 10 and now_art.minute == 30 and 45 <= now_art.second <= 55:
            if last_executed_day != today_date:
                try:
                    sys.stdout.write("\r" + " " * 100 + "\r")
                    sys.stdout.flush()
                except Exception:
                    pass
                logger.info("🔔 ¡Segundo 45 alcanzado! 10:30:45 AM ART (Apertura de Wall Street). Ejecutando automatización visual...")
                run_strategy_execution(engine, test_mode=False)
                last_executed_day = today_date

                if args.once:
                    logger.info("Modo --once activo. Finalizando bot.")
                    break

                time.sleep(60)
                continue

        status_line = f"\r⏳ Próxima ejecución: {DIAS_SEMANA[next_ny_open.weekday()]} {next_ny_open.strftime('%Y-%m-%d 10:30:45 ART')} | Faltan: {countdown_str}   "
        try:
            sys.stdout.write(status_line)
            sys.stdout.flush()
        except Exception:
            pass
        time.sleep(1)


if __name__ == "__main__":
    main()
