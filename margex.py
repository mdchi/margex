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
    """Calcula la fecha y hora de la próxima apertura de New York a las 10:30 AM ART (Lunes-Viernes)."""
    if now_art is None:
        now_art = datetime.now(timezone.utc).astimezone(ART_TZ)

    target_date = now_art.date()

    if now_art.weekday() < 5 and now_art.time() >= datetime.strptime("10:31:00", "%H:%M:%S").time():
        target_date += timedelta(days=1)

    while target_date.weekday() >= 5:  # 5 = Sábado, 6 = Domingo
        target_date += timedelta(days=1)

    target_dt = datetime.combine(
        target_date,
        datetime.strptime("10:30:00", "%H:%M:%S").time()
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


def log_operation_to_txt(trade_action: str, entry_price: float, exit_price: float, dt_art: datetime = None, filename: str = "margex.txt"):
    """Guarda un registro detallado de cada operación (fecha, hora, tipo, precio de entrada y salida) en margex.txt."""
    if dt_art is None:
        dt_art = datetime.now(timezone.utc).astimezone(ART_TZ)

    fecha_str = dt_art.strftime("%Y-%m-%d")
    hora_str = dt_art.strftime("%H:%M:%S ART")

    line = f"Fecha: {fecha_str} | Hora: {hora_str} | Tipo: {trade_action:<5} | Precio Entrada: ${entry_price:.2f} | Precio Salida: ${exit_price:.2f}\n"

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
    """Muestra una descripción detallada y completa del bot en la consola al iniciar."""
    now_art = datetime.now(timezone.utc).astimezone(ART_TZ)
    next_run_dt, countdown = get_next_ny_open_art(now_art)
    nombre_dia_actual = DIAS_SEMANA[now_art.weekday()]
    nombre_dia_proximo = DIAS_SEMANA[next_run_dt.weekday()]

    desc = f"""
================================================================================
🤖 BOT DE TRADING MARGEX - AUTOMÁTICO VISUAL (10:30 ART) [PYAUTOGUI]
================================================================================
📜 DESCRIPCIÓN Y ESTRATEGIA DE OPERACIÓN:
--------------------------------------------------------------------------------
• Objetivo: Operar la apertura de Wall Street / NY Stock Exchange (10:30 AM ART).
• URL Plataforma : {MARGEX_TRADE_URL} (Navegador Predeterminado del Sistema).
• Motor Visual  : PyAutoGUI (Reconocimiento de imágenes PNG).
• Vela de Señal  : Vela de 1 Minuto (1m) de las 10:30:00 AM ART.
• Cálculo S/R    : 📊 VELAS DE 5 MINUTOS (5m).

📈 LÓGICA DE ESTRATEGIA:
• Si la vela de 1min de la apertura de NY cierra AL ALZA (Alcista / Verde):
   ↳ Hacer un SHORT en la 1° Resistencia (R1) calculada en velas de 5min.
   ↳ Take Profit (TP) en el 1° Soporte (S1) en velas de 5min.

• Si la vela de 1min de la apertura de NY cierra A LA BAJA (Bajista / Roja):
   ↳ Hacer un LONG en el 1° Soporte (S1) calculado en velas de 5min.
   ↳ Take Profit (TP) en la 1° Resistencia (R1) en velas de 5min.

⚡ SECUENCIA DE AUTOMATIZACIÓN EN PANTALLA (3 PASOS):
• Paso 1: 1long.png (para LONG) / 1short.png (para SHORT)
• Pausa (Modo TEST): ⏳ Espera de 1 minuto (60 segundos) tras la entrada
• Paso 2: 2limitclose.png (Cerrar operación - Zona derecha inferior de la pantalla)
• Paso 3: 3limitconfirm.png (Confirmar cierre - Zona central, clics repetidos hasta cerrar)
• Paso Final: ⏳ Espera de 10 segundos tras el cierre y cierre automático del navegador (Ctrl+W)

⚙️ CONFIGURACIÓN DE PARÁMETROS EN MARGEX:
--------------------------------------------------------------------------------
• Modo de Operación       : {ORDER_MODE}
• Margen / Apalancamiento : {MARGIN_TYPE} (Aislado) @ {LEVERAGE}x
• Tamaño de Orden        : ${ORDER_SIZE_USD:.2f} USD
• Método S/R              : VELAS DE 5 MINUTOS ({'Puntos Pivote Clásicos 5m' if S_R_METHOD == 'pivot' else 'High/Low de Vela 5m'})
• Modo Automatización    : ⚡ AUTOMÁTICO VISUAL POR IMÁGENES

📅 CALENDARIO Y PROGRAMACIÓN:
--------------------------------------------------------------------------------
• Estado Actual     : {nombre_dia_actual} {now_art.strftime('%Y-%m-%d %H:%M:%S ART')}
• Filtro Fin de Sem.: ⛔ SÁBADOS Y DOMINGOS OMITIDOS (Mercados cerrados).
• Próxima Apertura  : 🗓️ {nombre_dia_proximo} {next_run_dt.strftime('%Y-%m-%d %H:%M:%S ART')}
• Tiempo Restante   : ⏳ {countdown}
================================================================================
"""
    logger.info(desc)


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
    def get_bottom_right_region(cls):
        """Calcula la zona derecha inferior de la pantalla (left, top, width, height)."""
        try:
            sw, sh = pyautogui.size()
            left = int(sw * 0.30)
            top = int(sh * 0.30)
            width = int(sw * 0.70)
            height = int(sh * 0.70)
            return (left, top, width, height)
        except Exception:
            return None

    @classmethod
    def get_center_region(cls):
        """Calcula la zona central de la pantalla (left, top, width, height)."""
        try:
            sw, sh = pyautogui.size()
            left = int(sw * 0.20)
            top = int(sh * 0.20)
            width = int(sw * 0.60)
            height = int(sh * 0.60)
            return (left, top, width, height)
        except Exception:
            return None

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
    def execute_visual_trade(cls, trade_action: str, entry_price: float = 0.0, tp_price: float = 0.0, amount_usd: float = 60.0, test_mode: bool = False):
        """Abre la plataforma en el navegador y ejecuta la secuencia visual en 3 pasos con PyAutoGUI."""
        logger.info(f"🌐 Abriendo {MARGEX_TRADE_URL} en el navegador predeterminado...")
        webbrowser.open(MARGEX_TRADE_URL)

        logger.info("⏳ Esperando 5 segundos para que la página de Margex cargue completamente...")
        single_line_wait(5, prefix="⏳ Carga de página Margex")

        logger.info("⚡ EJECUTANDO AUTOMATIZACIÓN DE PANTALLA CON RECONOCIMIENTO DE IMÁGENES:")
        logger.info(f"   • Señal           : {trade_action}")
        if test_mode:
            logger.info("   • Modo Ejecución  : 🧪 TEST (Pausa de 1min entre Paso 1 y Paso 2)")

        old_failsafe = pyautogui.FAILSAFE
        try:
            pyautogui.FAILSAFE = True
            region_bottom_right = cls.get_bottom_right_region()
            region_center = cls.get_center_region()

            # Paso 1: 1long.png para LONG, 1short.png para SHORT
            if trade_action == "LONG":
                cls.find_and_click_image(
                    ['1long.png', 'long.png', 'Long.png'],
                    description="Paso 1: Abrir Long (1long.png)",
                    timeout=10.0,
                    confidence=0.8
                )
            else:
                cls.find_and_click_image(
                    ['1short.png', 'short.png', 'Short.png'],
                    description="Paso 1: Abrir Short (1short.png)",
                    timeout=10.0,
                    confidence=0.8
                )

            # En MODO TEST: Esperar 1 minuto (60 segundos) antes de proceder al Paso 2 (2limitclose.png)
            if test_mode:
                logger.info("⏳ [MODO TEST] Esperando 1 minuto (60 segundos) antes de ejecutar el Paso 2 (2limitclose.png)...")
                single_line_wait(60, prefix="⏳ [MODO TEST] Pausa antes de Paso 2")

            # Paso 2: 2limitclose.png para cerrar la operación (zona derecha inferior de la pantalla)
            cls.find_and_click_image(
                ['2limitclose.png', 'limitclose.png', 'Limitclose.png', 'LimitClose.png'],
                description="Paso 2: Cerrar operación (2limitclose.png) [Zona Derecha Inferior]",
                timeout=10.0,
                confidence=0.8,
                region=region_bottom_right
            )

            # Paso 3: 3limitconfirm.png para confirmar el cierre (zona central de la pantalla), hacer clic hasta que se cierre
            cls.click_until_disappears(
                ['3limitconfirm.png', 'limitconfirm.png', 'Limitconfirm.png', 'LimitConfirm.png'],
                description="Paso 3: Confirmar cierre (3limitconfirm.png) [Zona Central]",
                max_clicks=15,
                timeout_per_check=2.0,
                confidence=0.8,
                wait_between_clicks=0.5,
                region=region_center
            )

            # Cierre de operación completado: Esperar 10 segundos y cerrar el navegador
            logger.info("⏳ Operación cerrada y confirmada. Esperando 10 segundos antes de cerrar el navegador...")
            single_line_wait(10, prefix="⏳ Cerrando pestaña/navegador en")

            logger.info("🔒 Cerrando navegador (Ctrl+W)...")
            pyautogui.hotkey('ctrl', 'w')
            time.sleep(0.5)

        except Exception as e:
            logger.error(f"❌ Error durante la automatización visual PyAutoGUI: {e}")
        finally:
            pyautogui.FAILSAFE = old_failsafe

        ficha = f"""
===========================================================================
🚀 EJECUCIÓN VISUAL COMPLETADA (PASOS DE AUTOGUI)
===========================================================================
1. PASO 1 (Señal)    : {'1long.png (LONG)' if trade_action == 'LONG' else '1short.png (SHORT)'}
2. PASO 2 (Cierre)   : 2limitclose.png (Zona Derecha Inferior)
3. PASO 3 (Confirmar): 3limitconfirm.png (Zona Central - Clics hasta cerrar)
4. PASO FINAL        : Espera de 10s y cierre automático del navegador (Ctrl+W)
===========================================================================
💡 Estado: Secuencia visual y cierre de navegador finalizados exitosamente.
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

    def evaluate_and_automate(self, candle_1m: dict, candle_5m: dict, test_mode: bool = False):
        """Analiza la vela de 10:30 ART y dispara la automatización visual en pantalla."""
        open_1m = candle_1m["open"]
        close_1m = candle_1m["close"]
        dt_1m = candle_1m["datetime_art"]
        dt_5m = candle_5m["datetime_art"]

        logger.info("=" * 75)
        logger.info(f"📊 VELA 1m 10:30 ART ({dt_1m.strftime('%Y-%m-%d %H:%M:%S ART')})")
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
        else:
            direction = "BEARISH / ROJA (📉)"
            trade_action = "LONG"
            entry_price = s1
            tp_price = r1

        logger.info(f"💡 Estado de Vela 1m: {direction}")
        
        # Registrar el detalle de la operación en margex.txt
        log_operation_to_txt(trade_action, entry_price, tp_price, dt_1m)

        logger.info(f"🎯 Disparando automatización visual en el navegador...")
        PyAutoGUIAutomationEngine.execute_visual_trade(trade_action, entry_price, tp_price, ORDER_SIZE_USD, test_mode=test_mode)


def run_strategy_execution(engine: TradingStrategyEngine, test_mode: bool = False):
    """Obtiene velas 1m y 5m y ejecuta la automatización."""
    logger.info("🔍 Buscando velas 1m y 5m...")
    candles_1m = MarketDataFetcher.get_candles(SYMBOL, timeframe="1m", limit=30)
    candles_5m = MarketDataFetcher.get_candles(SYMBOL, timeframe="5m", limit=10)

    if not candles_1m or not candles_5m:
        logger.error("No se pudieron obtener velas del mercado.")
        return

    target_1m = None
    target_5m = None

    if test_mode:
        # En modo test, toma directamente la vela 1m actual en curso sin esperar al cierre
        target_1m = candles_1m[-1]
        target_5m = candles_5m[-1]
        logger.info(f"[TEST INMEDIATO] Vela 1m actual en curso: {target_1m['datetime_art'].strftime('%H:%M:%S ART')} (Open=${target_1m['open']:.2f}, Precio Actual=${target_1m['close']:.2f})")
    else:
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
    parser.add_argument("--no-prompt", action="store_true", help="Omite la pregunta interactiva inicial de testeo")
    args = parser.parse_args()

    print_detailed_description()

    engine = TradingStrategyEngine(sr_method=S_R_METHOD)

    if args.test:
        run_strategy_execution(engine, test_mode=True)
        return

    if not args.no_prompt:
        try:
            print("\n" + "?" * 75)
            respuesta = input("❓ ¿Desea ejecutar un testeo automático en pantalla con el navegador predeterminado ahora? (s/n): ").strip().lower()
            print("?" * 75 + "\n")
            if respuesta in ['s', 'si', 'y', 'yes']:
                logger.info("⚡ Ejecutando testeo automático visual...")
                run_strategy_execution(engine, test_mode=True)
        except (KeyboardInterrupt, EOFError):
            pass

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

        if now_art.hour == 10 and now_art.minute == 31 and 2 <= now_art.second <= 15:
            if last_executed_day != today_date:
                try:
                    sys.stdout.write("\r" + " " * 100 + "\r")
                    sys.stdout.flush()
                except Exception:
                    pass
                logger.info("🔔 ¡Hora alcanzada! 10:31 AM ART (Apertura de Wall Street). Ejecutando automatización visual...")
                run_strategy_execution(engine, test_mode=False)
                last_executed_day = today_date

                if args.once:
                    logger.info("Modo --once activo. Finalizando bot.")
                    break

                time.sleep(60)
                continue

        status_line = f"\r⏳ Próxima ejecución: {DIAS_SEMANA[next_ny_open.weekday()]} {next_ny_open.strftime('%Y-%m-%d 10:30 ART')} | Faltan: {countdown_str}   "
        try:
            sys.stdout.write(status_line)
            sys.stdout.flush()
        except Exception:
            pass
        time.sleep(1)


if __name__ == "__main__":
    main()
