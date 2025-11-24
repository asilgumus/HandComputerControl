import cv2
import mediapipe as mp
import time
import numpy as np
import math
import webbrowser
import traceback # Detaylı hata takibi için
# import pygetwindow as gw # Artık kullanılmıyor
import platform # İşletim sistemini kontrol etmek için
# import pyautogui # Kaldırıldı
import os # Instagram/YouTube açmak için

# --- Ses Kontrolü ve OS Kontrolü ---
IS_WINDOWS = platform.system() == "Windows"
volume = None
MIN_VOL_DB = -65.0
MAX_VOL_DB = 0.0

if IS_WINDOWS:
    try:
        # import win32gui, win32con, win32api, pywintypes # Gerekmiyor
        from ctypes import cast, POINTER
        from comtypes import CLSCTX_ALL
        from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
        print("pycaw modülü başarıyla yüklendi.")
        devices = AudioUtilities.GetSpeakers()
        interface = devices.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
        volume = cast(interface, POINTER(IAudioEndpointVolume))
        print("Ses kontrol arayüzü başlatıldı.")
        try:
            vol_range = volume.GetVolumeRange()
            MIN_VOL_DB = vol_range[0]
            MAX_VOL_DB = vol_range[1]
        except Exception as e:
            print(f"Uyarı: Ses aralığı alınamadı: {e}")
        print(f"Ses Aralığı (dB): Min={MIN_VOL_DB:.2f}, Max={MAX_VOL_DB:.2f}")
    except ImportError:
        print("Uyarı: pycaw bulunamadı. Ses kontrolü çalışmayacak.")
        IS_WINDOWS = False
    except Exception as e:
        print(f"Hata: Ses kontrolü başlatılamadı: {e}")
        traceback.print_exc()
        IS_WINDOWS = False
else:
    print("Windows dışı sistem, ses kontrolü uygulanmadı.")


# --- MediaPipe Modüllerini Başlatma ---
from mediapipe.tasks import python
from mediapipe.tasks.python import vision
from mediapipe.framework.formats import landmark_pb2
mp_face_mesh = mp.solutions.face_mesh
mp_drawing = mp.solutions.drawing_utils
mp_drawing_styles = mp.solutions.drawing_styles
mp_hands = mp.solutions.hands

# --- Ayarlar ve Sabitler ---
RELATIVE_EXTENSION_THRESHOLD = 0.6
THUMB_DISTANCE_THRESHOLD = 0.07
MIN_VERTICAL_EXTENSION = 0.02
THUMB_DISTANCE_THRESHOLD_OPEN_HAND = 0.06
MIN_VERTICAL_FOR_OPEN_HAND = 0.01
CHIN_DISTANCE_THRESHOLD = 0.5
YOUTUBE_URL = "https://www.youtube.com"
INSTAGRAM_URL = "https://www.instagram.com"
ACTION_COOLDOWN_SECONDS = 1.5 # Genel aksiyon cooldown

# ----- YENİ Ayarlar -----
ACTION_HOLD_DURATION = 0.4 # Statik bir hareketi tetiklemek için basılı tutma süresi (sn)
CLENCH_TIME_THRESHOLD = 0.5 # Açık elden yumruğa geçişin algılanacağı max süre (sn)
CLENCH_COOLDOWN_SECONDS = 2.0 # İki hızlı yumruk arası min süre
# ------------------------

# Ses Kontrolü Ayarları (Pinch Yöntemi - Orta Parmak Aktivasyonu ile)
PINCH_MIN_DIST = 0.02   # Ses 0 (%0) için min pinch mesafesi (Başparmak-İşaret)
PINCH_MAX_DIST = 0.15   # Ses 1 (%100) için max pinch mesafesi (Başparmak-İşaret)
MIDDLE_THUMB_ACTIVATE_MIN_DIST = 0.10 # Bu mesafeyi AŞINCA aktifleşir (DENEYİN!)
MIDDLE_THUMB_DEACTIVATE_MAX_DIST = 0.08 # Bu mesafenin ALTINA İNİNCE deaktifleşir (DENEYİN!)
VOLUME_SET_INTERVAL = 0.05


# --- Parmak Tespiti ve Yardımcı Fonksiyonlar ---
tip_ids = [4, 8, 12, 16, 20]
pip_ids = [3, 6, 10, 14, 18]
mcp_ids = [2, 5, 9, 13, 17]
finger_names = ["Başparmak", "İşaret", "Orta", "Yüzük", "Serçe"]

def calculate_distance(p1, p2):
    if p1 is None or p2 is None or not all(hasattr(p, attr) for p in [p1, p2] for attr in ['x', 'y', 'z']):
        return float('inf')
    try:
        return math.sqrt((p1.x - p2.x)**2 + (p1.y - p2.y)**2 + (p1.z - p2.z)**2)
    except Exception as e:
        return float('inf')

def get_landmark(landmarks, index):
    if landmarks and 0 <= index < len(landmarks):
        return landmarks[index]
    return None

def is_likely_open_hand(landmarks):
    if not landmarks:
        return False
    thumb_tip = get_landmark(landmarks, tip_ids[0])
    thumb_ip = get_landmark(landmarks, pip_ids[0])
    index_finger_mcp = get_landmark(landmarks, 5)
    if not all([thumb_tip, thumb_ip, index_finger_mcp]):
        return False
    thumb_distance = calculate_distance(thumb_tip, index_finger_mcp)
    is_thumb_open = (thumb_tip.y < thumb_ip.y and
                     thumb_distance > THUMB_DISTANCE_THRESHOLD_OPEN_HAND)
    if not is_thumb_open:
        return False
    for id in range(1, 5):
        finger_tip = get_landmark(landmarks, tip_ids[id])
        finger_pip = get_landmark(landmarks, pip_ids[id])
        if not finger_tip or not finger_pip:
            return False
        vertical_diff = finger_pip.y - finger_tip.y
        if not (finger_tip.y < finger_pip.y and vertical_diff > MIN_VERTICAL_FOR_OPEN_HAND):
            return False
    return True

# ----- determine_hand_state (Instagram eklendi) -----
def determine_hand_state(hand_landmarks):
    """
    Genel el durumunu + Instagram durumunu belirler.
    """
    if not hand_landmarks:
        return None
    landmarks = hand_landmarks
    if is_likely_open_hand(landmarks):
        return None

    finger_extensions = [0.0] * 5
    thumb_tip = get_landmark(landmarks, tip_ids[0])
    thumb_ip = get_landmark(landmarks, pip_ids[0])
    index_finger_mcp = get_landmark(landmarks, 5)
    if all([thumb_tip, thumb_ip, index_finger_mcp]):
        thumb_distance = calculate_distance(thumb_tip, index_finger_mcp)
        if thumb_tip.y < thumb_ip.y and thumb_distance > THUMB_DISTANCE_THRESHOLD:
            finger_extensions[0] = thumb_distance
    for id in range(1, 5):
        finger_tip = get_landmark(landmarks, tip_ids[id])
        finger_pip = get_landmark(landmarks, pip_ids[id])
        if finger_tip and finger_pip:
            if finger_tip.y < finger_pip.y:
                vertical_extension = finger_pip.y - finger_tip.y
                if vertical_extension > MIN_VERTICAL_EXTENSION:
                    finger_extensions[id] = vertical_extension

    open_finger_indices = [i for i, ext in enumerate(finger_extensions) if ext > 0]

    # 1. Yumruk Kontrolü
    if not open_finger_indices:
        return "Yumruk"

    # 2. Özel Tek Parmak Hareketleri
    # Instagram (Sadece Yüzük veya Yüzük+Başparmak)
    if 3 in open_finger_indices and 1 not in open_finger_indices and 2 not in open_finger_indices and 4 not in open_finger_indices:
        if finger_extensions[3] > 0:
            return "Instagram"

    # 3. Diğer Kombinasyonlar
    max_extension = max(finger_extensions)
    if max_extension <= 0:
        return "Yumruk"
    final_open_indices = [i for i, ext in enumerate(finger_extensions) if ext > max_extension * RELATIVE_EXTENSION_THRESHOLD]
    if not final_open_indices:
        return "Yumruk"
    if len(final_open_indices) == 5:
        return None
    open_fingers_names = [finger_names[i] for i in final_open_indices]
    return ", ".join(open_fingers_names) + " Açık"

# ----- check_ring_pinky_closed (Pinch aktivasyonu için) -----
def check_ring_pinky_closed(landmarks):
    """Yüzük ve Serçe parmakların kapalı olup olmadığını kontrol eder."""
    if not landmarks:
        return False
    for id_index in [3, 4]: # Yüzük(3), Serçe(4)
        finger_tip = get_landmark(landmarks, tip_ids[id_index])
        finger_pip = get_landmark(landmarks, pip_ids[id_index])
        if not finger_tip or not finger_pip:
            return False # Landmark yoksa güvenli değil
        # Eğer uç PIP'den yukarıdaysa (min eşiği aşıyorsa) AÇIKTIR
        if finger_tip.y < finger_pip.y and (finger_pip.y - finger_tip.y) > MIN_VERTICAL_EXTENSION:
            return False # Bir tanesi bile açıksa False dön
    return True # İkisi de kapalıysa True


# --- Global Değişkenler ---
latest_determined_state = None
latest_landmarks = None
previous_printed_state = "initial"
# netflix_action_taken kaldırıldı
chin_landmark_coords = None
last_action_time = 0 # Tüm aksiyonlar için ortak cooldown
last_volume_set_time = 0
is_pinch_control_active = False # Aktivasyon için yeni bayrak adı
previous_hand_state = None # Önceki karedeki el durumu
last_state_change_time = time.time() # <<<--- BAŞLANGIÇ DEĞERİ EKLENDİ
last_clench_action_time = 0 # Hızlı yumruk aksiyonunun zamanı

# --- Geri Çağrı Fonksiyonu (El için) ---
def process_recognition_result(result: vision.GestureRecognizerResult, output_image: mp.Image, timestamp_ms: int):
    global latest_determined_state, latest_landmarks, previous_hand_state, last_state_change_time
    current_landmarks = result.hand_landmarks[0] if (result.hand_landmarks and result.hand_landmarks[0]) else None
    current_state = determine_hand_state(current_landmarks) if current_landmarks else None

    # Durum değişikliğini takip et
    if current_state != latest_determined_state:
        previous_hand_state = latest_determined_state # Önceki durumu sakla
        last_state_change_time = time.time() # Değişim zamanını kaydet
        # print(f"[State Change CB] {previous_hand_state} -> {current_state} at {last_state_change_time:.2f}") # Debug

    latest_determined_state = current_state
    latest_landmarks = [current_landmarks] if current_landmarks else None

# bring_window_to_front_windows kaldırıldı

# --- Gesture Recognizer Kurulumu ---
base_options_gr = python.BaseOptions(model_asset_path='gesture_recognizer.task')
options_gr = vision.GestureRecognizerOptions(
    base_options=base_options_gr,
    running_mode=vision.RunningMode.LIVE_STREAM,
    num_hands=1,
    min_hand_detection_confidence=0.5,
    min_hand_presence_confidence=0.5,
    min_tracking_confidence=0.5,
    result_callback=process_recognition_result
)
try:
    recognizer = vision.GestureRecognizer.create_from_options(options_gr)
    print("Gesture Recognizer başarıyla oluşturuldu.")
except Exception as e:
    print(f"Hata: GR oluşturulamadı! {e}")
    traceback.print_exc()
    exit()

# --- Face Mesh Kurulumu ---
try:
    face_mesh = mp_face_mesh.FaceMesh(
        max_num_faces=1,
        refine_landmarks=True,
        min_detection_confidence=0.5,
        min_tracking_confidence=0.5)
    print("Face Mesh başarıyla oluşturuldu.")
except Exception as e:
    print(f"Hata: FM oluşturulamadı: {e}")
    traceback.print_exc()
    exit()


# --- Ana Döngü ---
cap = cv2.VideoCapture(0)
if not cap.isOpened():
    print("Hata: Kamera açılamadı.")
    exit()

print("Kameradan görüntü bekleniyor...")
print("------------------------------------")
frame_timestamp_ms = 0

while cap.isOpened():
    try:
        current_time = time.time()

        success, frame = cap.read()
        if not success:
            print("Uyarı: Kameradan boş kare alındı.")
            time.sleep(0.1)
            continue

        frame = cv2.flip(frame, 1)
        frame_height, frame_width, _ = frame.shape
        display_image = frame.copy()

        # --- 1. Yüz Tespiti ---
        chin_landmark_coords = None
        face_detected = False
        try:
            frame.flags.writeable = False
            rgb_frame_face = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            results_face = face_mesh.process(rgb_frame_face)
            frame.flags.writeable = True
            if results_face.multi_face_landmarks:
                face_detected = True
                face_landmarks = results_face.multi_face_landmarks[0]
                chin_landmark = get_landmark(face_landmarks.landmark, 152)
                if chin_landmark:
                    chin_landmark_coords = chin_landmark
        except Exception as e:
            print(f"Hata: Yüz tespiti sırasında: {e}")

        # --- 2. El Hareketi Tanıma (Asenkron Tetikleme) ---
        try:
            rgb_frame_hand = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb_frame_hand)
            frame_timestamp_ms = int(current_time * 1000)
            recognizer.recognize_async(mp_image, frame_timestamp_ms)
        except Exception as e:
            print(f"Hata: El tanıma (recognize_async) sırasında: {e}")
            continue

        # --- 3. Sonuçları Kullan ve Aksiyonları Tetikle ---
        current_hand_state = latest_determined_state
        hand_landmarks = latest_landmarks[0] if (latest_landmarks and isinstance(latest_landmarks, list) and len(latest_landmarks) > 0) else None

        is_fist = (current_hand_state == "Yumruk")
        is_open_hand = (current_hand_state is None)
        is_instagram_gesture = (current_hand_state == "Instagram")
        hand_landmarks_available = hand_landmarks is not None

        is_hand_far_from_chin = True
        distance_hand_chin = float('inf')
        if hand_landmarks_available and face_detected and chin_landmark_coords:
            wrist_landmark = get_landmark(hand_landmarks, 0)
            if wrist_landmark:
                distance_hand_chin = calculate_distance(wrist_landmark, chin_landmark_coords)
                if distance_hand_chin <= CHIN_DISTANCE_THRESHOLD:
                    is_hand_far_from_chin = False

        # --- Aksiyonları Belirle (Orta Parmak-Başparmak Aktivasyonu ile Pinch) ---
        pinch_distance = float('inf')
        middle_thumb_distance = float('inf')
        thumb_tip = None
        index_tip = None
        middle_tip = None
        ring_pinky_are_closed = False # Aktivasyon için kontrol

        if hand_landmarks_available:
            thumb_tip = get_landmark(hand_landmarks, tip_ids[0])
            index_tip = get_landmark(hand_landmarks, tip_ids[1])
            middle_tip = get_landmark(hand_landmarks, tip_ids[2])
            if thumb_tip and index_tip:
                pinch_distance = calculate_distance(thumb_tip, index_tip)
            if middle_tip and thumb_tip:
                middle_thumb_distance = calculate_distance(middle_tip, thumb_tip)
            ring_pinky_are_closed = check_ring_pinky_closed(hand_landmarks)

        # ----- Pinch Aktivasyon/Deaktivasyon Mantığı -----
        if not is_pinch_control_active and \
           middle_thumb_distance > MIDDLE_THUMB_ACTIVATE_MIN_DIST and \
           ring_pinky_are_closed and \
           not is_fist and \
           not is_open_hand and \
           not is_instagram_gesture and \
           is_hand_far_from_chin:
            is_pinch_control_active = True
            last_volume_set_time = 0
            print(f">>> Ses Kontrolü (Pinch) AKTİF (M-T Dist: {middle_thumb_distance:.3f}) <<<")

        elif is_pinch_control_active:
            if middle_thumb_distance < MIDDLE_THUMB_DEACTIVATE_MAX_DIST or \
               not ring_pinky_are_closed or \
               is_fist or \
               is_open_hand or \
               is_instagram_gesture or \
               not is_hand_far_from_chin or \
               not hand_landmarks_available:
                is_pinch_control_active = False
                print(f">>> Ses Kontrolü (Pinch) DEAKTİF (M-T Dist: {middle_thumb_distance:.3f}) <<<")
        # ----------------------------------------------------------

        # --- Hızlı Yumruk (Instagram) Tespiti ---
        quick_clench_detected = False
        if is_fist and previous_hand_state is None and \
           (current_time - last_state_change_time) < CLENCH_TIME_THRESHOLD:
            quick_clench_detected = True


        # --- Aksiyonları Tetikle (Ortak Cooldown ile) ---
        can_trigger_general_action = current_time - last_action_time > ACTION_COOLDOWN_SECONDS
        can_trigger_clench_action = current_time - last_clench_action_time > CLENCH_COOLDOWN_SECONDS

        # --- Aksiyon 1: YouTube (Statik Yumruk) ---
        is_fist_held = is_fist and (current_time - last_state_change_time >= ACTION_HOLD_DURATION)
        if is_fist_held and is_hand_far_from_chin and not is_pinch_control_active and \
           not quick_clench_detected and can_trigger_general_action:
            print(f"Statik Yumruk algılandı ({current_time - last_state_change_time:.2f}s > {ACTION_HOLD_DURATION}s). YouTube açılıyor...")
            try:
                command = f'start {YOUTUBE_URL}' if IS_WINDOWS else f'open "{YOUTUBE_URL}"'
                os.system(command)
                last_action_time = current_time # Cooldown'u başlat
                print(f"[Debug] YouTube Aksiyonu Tamamlandı -> last_action_time = {last_action_time:.2f}")
            except Exception as e:
                print(f"Hata: Tarayıcı açılamadı (os.system): {e}")
                last_action_time = current_time

        # --- Aksiyon 2: Ses Kontrolü (Pinch Mesafesi - AKTİF Modda) ---
        if IS_WINDOWS and volume and is_pinch_control_active:
             last_action_time = current_time # Ortak cooldown'u güncelle
             if current_time - last_volume_set_time > VOLUME_SET_INTERVAL:
                 if pinch_distance != float('inf'): # Başparmak-İşaret mesafesini kullan
                     volume_level_scalar = np.interp(pinch_distance, [PINCH_MIN_DIST, PINCH_MAX_DIST], [0.0, 1.0])
                     volume_level_scalar = max(0.0, min(1.0, volume_level_scalar))
                     try:
                         volume.SetMasterVolumeLevelScalar(volume_level_scalar, None)
                         last_volume_set_time = current_time
                         print(f"Ses Ayarı (Pinch Aktif) -> Mesafe(B-İ): {pinch_distance:.3f} => Scalar: {volume_level_scalar:.2f}")
                     except Exception as e: print(f"Hata: Ses seviyesi ayarlanamadı (Pinch Aktif): {e}")

        # --- Aksiyon 3: Instagram Açma (Hızlı Yumruk) ---
        if quick_clench_detected and is_hand_far_from_chin and not is_pinch_control_active and can_trigger_clench_action:
            print(f"Hızlı Yumruk algılandı! Instagram açılıyor...")
            try:
                command = f'start {INSTAGRAM_URL}' if IS_WINDOWS else f'open "{INSTAGRAM_URL}"'
                os.system(command)
                last_clench_action_time = current_time # Hızlı yumruk cooldown'unu başlat
                last_action_time = current_time # Genel cooldown'u da başlat
                print(f"[Debug] Instagram Aksiyonu Tamamlandı -> last_clench_action_time = {last_clench_action_time:.2f}")
            except Exception as e:
                 print(f"Hata: Instagram açılamadı (os.system): {e}")
                 traceback.print_exc()
                 last_clench_action_time = current_time
                 last_action_time = current_time

        # --- Aksiyon Sıfırlama (Gerekmiyor) ---


        # --- Konsola Yazdırma ---
        new_state_detected = current_hand_state != previous_printed_state
        status_message = ""

        if is_pinch_control_active: # Ses kontrol modu aktifse
             try: current_vol_scalar = volume.GetMasterVolumeLevelScalar(); status_message = f"Algılanan Durum: Ses Kontrolü (Pinch) Aktif (Ses: {current_vol_scalar:.0%})"
             except Exception: status_message = "Algılanan Durum: Ses Kontrolü (Pinch) Aktif"
             if previous_printed_state != "PinchControlActive": print(status_message)
             previous_printed_state = "PinchControlActive"

        elif new_state_detected: # Ses kontrolü aktif değil AMA durum değiştiyse
            state_to_print = current_hand_state
            if state_to_print is None and previous_printed_state is not None:
                 status_message = "Algılanan Durum: Normal (Açık El)"
            # Instagram durumu determine_hand_state'ten kaldırıldı
            elif state_to_print is not None: # Yumruk veya diğer genel durumlar
                 status_message = f"Algılanan Durum: {state_to_print}"
                 if is_fist:
                      if not is_hand_far_from_chin: filter_status = f"(Filtre: Yüze Yakın - M: {distance_hand_chin:.3f})"
                      else: filter_status = f"(Filtre: Uzakta - M: {distance_hand_chin:.3f})"
                      status_message += f" {filter_status}"

            is_on_cooldown = (current_time - last_action_time <= ACTION_COOLDOWN_SECONDS)
            is_clench_on_cooldown = (current_time - last_clench_action_time <= CLENCH_COOLDOWN_SECONDS)

            # Cooldown bilgisini göster
            if is_fist and is_hand_far_from_chin and is_on_cooldown:
                 if not can_trigger_general_action:
                    status_message += " (Genel Cooldown Aktif)"
            # if quick_clench_detected and is_hand_far_from_chin and is_clench_on_cooldown: # Hızlı yumruk cooldown bilgisi
            #      if not can_trigger_clench_action:
            #         status_message += " (Hızlı Yumruk Cooldown Aktif)"

            if status_message: print(status_message)
            previous_printed_state = current_hand_state


        # --- Landmarkları Çiz (El) ---
        try:
            if hand_landmarks_available:
                 hand_landmarks_proto = landmark_pb2.NormalizedLandmarkList()
                 hand_landmarks_proto.landmark.extend([ landmark_pb2.NormalizedLandmark(x=lm.x, y=lm.y, z=lm.z) for lm in hand_landmarks if lm is not None ])
                 if hand_landmarks_proto.landmark:
                     mp_drawing.draw_landmarks(display_image, hand_landmarks_proto, mp_hands.HAND_CONNECTIONS, mp_drawing_styles.get_default_hand_landmarks_style(), mp_drawing_styles.get_default_hand_connections_style())
                     # Pinch kontrolü AKTİFSE çizgi ve ses seviyesini çiz
                     if is_pinch_control_active:
                          thumb_tip_pt = get_landmark(hand_landmarks, tip_ids[0])
                          index_tip_pt = get_landmark(hand_landmarks, tip_ids[1])
                          if thumb_tip_pt and index_tip_pt:
                              cv2.line(display_image, (int(thumb_tip_pt.x * frame_width), int(thumb_tip_pt.y * frame_height)), (int(index_tip_pt.x * frame_width), int(index_tip_pt.y * frame_height)), (255, 0, 255), 3)
                              mid_x = int((thumb_tip_pt.x + index_tip_pt.x) / 2 * frame_width); mid_y = int((thumb_tip_pt.y + index_tip_pt.y) / 2 * frame_height)
                              try: vol_percent = volume.GetMasterVolumeLevelScalar() * 100; cv2.putText(display_image, f"Ses: {int(vol_percent)}%", (mid_x + 10, mid_y), cv2.FONT_HERSHEY_PLAIN, 2, (255, 0, 255), 2)
                              except Exception: pass
                     # Instagram/PlayPause ikonları kaldırıldı

        except Exception as e: print(f"Hata: El landmarkları çizimi sırasında: {e}")

        # --- Görüntüyü Göster ---
        try: cv2.imshow('Hareket Algılama ve Kontrol', display_image)
        except Exception as e: print(f"Hata: Görüntü gösterimi (imshow) sırasında: {e}")

        # --- Çıkış Kontrolü ---
        key = cv2.waitKey(5) & 0xFF
        if key == ord('q'): break

    except Exception as e:
        print(f"\n!!! Ana Döngüde Beklenmedik Hata Yakalandı !!!"); print(f"Hata: {e}"); traceback.print_exc(); break

# --- Kaynakları Serbest Bırak ---
print("------------------------------------"); print("Recognizer ve FaceMesh kapatılıyor...")
if 'recognizer' in locals() and recognizer: recognizer.close()
if 'face_mesh' in locals() and face_mesh: face_mesh.close()
if 'cap' in locals() and cap: cap.release()
cv2.destroyAllWindows(); print("Program sonlandırıldı.")