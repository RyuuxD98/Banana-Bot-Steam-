# ==========================================
# BANANADA BOT (HYBRID UI VERSION)
# ==========================================

import customtkinter as ctk
import cv2
import numpy as np
import win32gui
import win32ui
import win32con
import win32api
import threading
import time
import keyboard
import pytesseract
import re
import json
from ctypes import windll

# ==============================
# CONFIG
# ==============================

WINDOW_TITLE = "Banana"
SCAN_INTERVAL = 0.15
CLICK_COOLDOWN = 0.6
OCR_ACTIVE_DURATION = 10  # segundos

pytesseract.pytesseract.tesseract_cmd = r"K:\PROGRAMAS\Tesseract-OCR\tesseract.exe"

LOWER_RED_1 = np.array([0,160,120])
UPPER_RED_1 = np.array([6,255,255])
LOWER_RED_2 = np.array([174,160,120])
UPPER_RED_2 = np.array([180,255,255])

# ==============================
# GLOBAL STATE
# ==============================

running = False
program_alive = True
heart_roi = None
ocr_roi = None
ocr_session_max = 0
ocr_total_hearts = 0
last_click_time = 0
heart_counter = 0
ocr_trigger = False
ocr_trigger_time = 0
# TIMER
bot_start_time = None
total_active_time = 0


# ==============================
# WINDOW CAPTURE
# ==============================

def find_window(title):
    hwnd = win32gui.FindWindow(None, title)
    if not hwnd:
        raise Exception("Janela nao encontrada.")
    return hwnd

def capture_window(hwnd):
    left, top, right, bottom = win32gui.GetClientRect(hwnd)
    width = right - left
    height = bottom - top

    hwndDC = win32gui.GetWindowDC(hwnd)
    mfcDC = win32ui.CreateDCFromHandle(hwndDC)
    saveDC = mfcDC.CreateCompatibleDC()

    saveBitMap = win32ui.CreateBitmap()
    saveBitMap.CreateCompatibleBitmap(mfcDC, width, height)
    saveDC.SelectObject(saveBitMap)

    windll.user32.PrintWindow(hwnd, saveDC.GetSafeHdc(), 3)

    bmpinfo = saveBitMap.GetInfo()
    bmpstr = saveBitMap.GetBitmapBits(True)

    img = np.frombuffer(bmpstr, dtype=np.uint8)
    img.shape = (bmpinfo['bmHeight'], bmpinfo['bmWidth'], 4)

    win32gui.DeleteObject(saveBitMap.GetHandle())
    saveDC.DeleteDC()
    mfcDC.DeleteDC()
    win32gui.ReleaseDC(hwnd, hwndDC)

    return cv2.cvtColor(img, cv2.COLOR_BGRA2BGR)

# ==============================
# ROI SELECTION
# ==============================

def select_roi_from_window(hwnd, title):
    frame = capture_window(hwnd)
    clone = frame.copy()

    selecting = {"start": None, "roi": None, "cancel": False}

    def mouse(event, x, y, flags, param):
        if event == cv2.EVENT_LBUTTONDOWN:
            selecting["start"] = (x, y)

        elif event == cv2.EVENT_MOUSEMOVE and selecting["start"]:
            temp = clone.copy()
            cv2.rectangle(temp, selecting["start"], (x, y), (0,255,0), 2)
            cv2.imshow(title, temp)

        elif event == cv2.EVENT_LBUTTONUP:
            x1,y1 = selecting["start"]
            x2,y2 = x,y

            selecting["roi"] = (
                min(x1,x2),
                min(y1,y2),
                abs(x2-x1),
                abs(y2-y1)
            )

    cv2.imshow(title, frame)
    cv2.setMouseCallback(title, mouse)

    while selecting["roi"] is None and not selecting["cancel"]:
        if cv2.waitKey(1) & 0xFF == 27:
            selecting["cancel"] = True

    cv2.destroyWindow(title)
    cv2.waitKey(1)

    return None if selecting["cancel"] else selecting["roi"]

# ==============================
# HEART DETECTION
# ==============================

def detect_heart(frame):
    if not heart_roi:
        return None

    x,y,w,h = heart_roi
    roi = frame[y:y+h, x:x+w]

    hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)

    mask1 = cv2.inRange(hsv, LOWER_RED_1, UPPER_RED_1)
    mask2 = cv2.inRange(hsv, LOWER_RED_2, UPPER_RED_2)
    mask = cv2.bitwise_or(mask1, mask2)

    mask = cv2.GaussianBlur(mask,(5,5),0)

    contours,_ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    for cnt in contours:
        if cv2.contourArea(cnt) < 200:
            continue

        M = cv2.moments(cnt)
        if M["m00"] == 0:
            continue

        cx = int(M["m10"]/M["m00"])
        cy = int(M["m01"]/M["m00"])

        return (x+cx, y+cy)

    return None

# ==============================
# DOUBLE CLICK
# ==============================

def double_click_with_restore(hwnd, x, y):
    sx, sy = win32gui.ClientToScreen(hwnd, (x,y))
    original = win32api.GetCursorPos()

    win32api.SetCursorPos((sx, sy))
    time.sleep(0.05)

    for _ in range(2):
        win32api.mouse_event(win32con.MOUSEEVENTF_LEFTDOWN, 0, 0)
        win32api.mouse_event(win32con.MOUSEEVENTF_LEFTUP, 0, 0)
        time.sleep(0.25)

    win32api.SetCursorPos(original)

# ==============================
# BOT LOOP
# ==============================

def bot_loop(hwnd):
    global last_click_time, heart_counter
    global ocr_trigger, ocr_trigger_time

    while program_alive:
        if not running:
            time.sleep(0.05)
            continue

        frame = capture_window(hwnd)
        center = detect_heart(frame)

        if center:
            now = time.time()

            if now - last_click_time >= CLICK_COOLDOWN:
                double_click_with_restore(hwnd, center[0], center[1])
                last_click_time = now
                heart_counter += 1

                ocr_trigger = True
                ocr_trigger_time = time.time()

        time.sleep(SCAN_INTERVAL)

# ==============================
# OCR LOOP
# ==============================

def ocr_loop(hwnd):
    global ocr_total_hearts, ocr_session_max
    global ocr_trigger, ocr_trigger_time

    while program_alive:
        if not running or not ocr_roi:
            time.sleep(0.5)
            continue

        if not ocr_trigger:
            time.sleep(0.2)
            continue

        if time.time() - ocr_trigger_time > OCR_ACTIVE_DURATION:
            if ocr_session_max > 0:
                ocr_total_hearts += ocr_session_max
                ocr_session_max = 0

            ocr_trigger = False
            time.sleep(0.2)
            continue

        frame = capture_window(hwnd)
        x, y, w, h = ocr_roi
        roi = frame[y:y+h, x:x+w]

        gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)
        gray = cv2.resize(gray, None, fx=1.6, fy=1.6)
        gray = cv2.threshold(gray, 150, 255, cv2.THRESH_BINARY)[1]

        text = pytesseract.image_to_string(gray)
        match = re.search(r"\d+", text)

        if match:
            value = int(match.group())
            if value > ocr_session_max:
                ocr_session_max = value

        time.sleep(1)

# ==============================
# CONFIG SAVE / LOAD
# ==============================

def save_config():
    config = {"heart_roi": heart_roi, "ocr_roi": ocr_roi}
    with open("config.json", "w") as f:
        json.dump(config, f)
    print("Configuração salva.")

def load_config():
    global heart_roi, ocr_roi
    try:
        with open("config.json", "r") as f:
            config = json.load(f)

        heart_roi = tuple(config["heart_roi"]) if config["heart_roi"] else None
        ocr_roi = tuple(config["ocr_roi"]) if config["ocr_roi"] else None

        print("Configuração carregada.")
    except:
        print("Nenhuma configuração encontrada.")

# ==============================
# UI
# ==============================

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("dark-blue")

app = ctk.CTk()
app.title("Bananada Bot Hybrid")
app.geometry("520x450")

tabview = ctk.CTkTabview(app)
tabview.pack(fill="both", expand=True, padx=20, pady=20)

tab_bot = tabview.add("BOT")
tab_config = tabview.add("CONFIG")

status_label = ctk.CTkLabel(tab_bot,text="PAUSADO",font=("Segoe UI",28))
status_label.pack(pady=20)

total_label = ctk.CTkLabel(tab_bot,text="Corações: 0",font=("Segoe UI",20))
total_label.pack(pady=10)
timer_label = ctk.CTkLabel(tab_bot,text="Tempo ativo: 00:00:00",font=("Segoe UI",18))
timer_label.pack(pady=5)

cph_label = ctk.CTkLabel(tab_bot,text="Corações/hora: 0",font=("Segoe UI",18))
cph_label.pack(pady=5)


def toggle_bot():
    global running, bot_start_time, total_active_time

    running = not running

    if running:
        bot_start_time = time.time()
    else:
        if bot_start_time:
            total_active_time += time.time() - bot_start_time
            bot_start_time = None

    status_label.configure(
        text="ONLINE" if running else "PAUSADO",
        text_color="green" if running else "red"
    )

def reset_session():
    global ocr_total_hearts
    global total_active_time
    global bot_start_time
    global ocr_session_max

    ocr_total_hearts = 0
    ocr_session_max = 0
    total_active_time = 0

    if running:
        bot_start_time = time.time()


ctk.CTkButton(tab_bot,text="Start / Stop (F8)",command=toggle_bot).pack(pady=10)
ctk.CTkButton(tab_bot,text="Reset Sessão",command=reset_session).pack(pady=5)


hwnd = find_window(WINDOW_TITLE)
load_config()

def select_heart_area():
    global heart_roi
    heart_roi = select_roi_from_window(hwnd, "Selecione Area dos Coracoes")

def select_ocr_area():
    global ocr_roi
    ocr_roi = select_roi_from_window(hwnd, "Selecione Area do OCR")

ctk.CTkButton(tab_config,text="Selecionar Área dos Corações",command=select_heart_area).pack(pady=15)
ctk.CTkButton(tab_config,text="Selecionar Área do OCR",command=select_ocr_area).pack(pady=10)
ctk.CTkButton(tab_config,text="Salvar Configurações",command=save_config).pack(pady=20)

def update_ui():
    global total_active_time

    active_time = total_active_time

    if running and bot_start_time:
        active_time += time.time() - bot_start_time

    hours = int(active_time // 3600)
    minutes = int((active_time % 3600) // 60)
    seconds = int(active_time % 60)

    timer_label.configure(text=f"Tempo ativo: {hours:02}:{minutes:02}:{seconds:02}")
    total_label.configure(text=f"Corações: {ocr_total_hearts}")

    if active_time > 0:
        cph = (ocr_total_hearts / active_time) * 3600
    else:
        cph = 0

    cph_label.configure(text=f"Corações/hora: {int(cph)}")

    app.after(1000,update_ui)


def toggle_window_visibility():
    if app.state() == "withdrawn":
        app.deiconify()
    else:
        app.withdraw()

def show_rois_overlay():
    frame = capture_window(hwnd)

    if heart_roi:
        x,y,w,h = heart_roi
        cv2.rectangle(frame,(x,y),(x+w,y+h),(0,255,0),2)

    if ocr_roi:
        x,y,w,h = ocr_roi
        cv2.rectangle(frame,(x,y),(x+w,y+h),(255,0,0),2)

    cv2.imshow("ROIs Preview",frame)
    cv2.waitKey(1500)
    cv2.destroyWindow("ROIs Preview")

def shutdown():
    global program_alive
    program_alive = False
    app.destroy()

threading.Thread(target=bot_loop,args=(hwnd,),daemon=True).start()
threading.Thread(target=ocr_loop,args=(hwnd,),daemon=True).start()

keyboard.add_hotkey("insert", toggle_window_visibility)
keyboard.add_hotkey("f9", show_rois_overlay)
keyboard.add_hotkey("f8", toggle_bot)
keyboard.add_hotkey("end", shutdown)

update_ui()
app.mainloop()
