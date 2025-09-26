
import flet as ft
import cv2
import numpy as np
import base64

# === Константы приложения ===
DEFAULT_POINT_RADIUS = 8
DEFAULT_PREVIEW_SIZE = 120
DEFAULT_PREVIEW_ZOOM = 3
DEFAULT_ZOOM_MIN = 0.1
DEFAULT_ZOOM_MAX = 10.0
DEFAULT_ZOOM_STEP = 0.001
DEFAULT_IMAGE_FIT = ft.ImageFit.NONE
DEFAULT_STACK_CLIP = ft.ClipBehavior.HARD_EDGE
DEFAULT_SPLIT_HANDLE_WIDTH = 16
DEFAULT_SPLIT_HANDLE_HEIGHT = 30
DEFAULT_SPLIT_LINE_WIDTH = 2
DEFAULT_BORDER_RADIUS = 5
DEFAULT_BORDER_COLOR_SRC = "red"
DEFAULT_BORDER_COLOR_DST = "blue"
DEFAULT_PREVIEW_BG = "white"
DEFAULT_PREVIEW_BORDER_COLOR = ft.Colors.BLACK
DEFAULT_PREVIEW_BORDER_WIDTH = 2
DEFAULT_PREVIEW_OVERLAY_OFFSET = 20
DEFAULT_STATUS_TEXT = "Загрузите изображения"

POINT_RADIUS = DEFAULT_POINT_RADIUS
PREVIEW_SIZE = DEFAULT_PREVIEW_SIZE
PREVIEW_ZOOM = DEFAULT_PREVIEW_ZOOM


# Вспомогательные функции
def cv2_to_base64(img):
    """
    Кодирует изображение OpenCV (numpy array) в строку base64 для передачи в Flet Image.
    """
    _, buf = cv2.imencode(".jpg", img)
    b64_str = base64.b64encode(buf).decode("utf-8")
    return b64_str


def load_image(path: str):
    """
    Загружает изображение по указанному пути. Возвращает numpy array.
    """
    img = cv2.imread(path)
    if img is None:
        raise ValueError(f"Не удалось загрузить изображение {path}")
    return img


def make_black_image(w, h):
    """
    Создает черное изображение заданного размера (w, h).
    """
    return np.zeros((h, w, 3), dtype=np.uint8)


class Point:
    """
    Класс для хранения координат точки (float x, float y).
    Используется для хранения точек на изображениях.
    """
    def __init__(self, x, y):
        self.x = float(x)
        self.y = float(y)

    def to_tuple(self):
        """Возвращает координаты точки в виде кортежа (x, y)."""
        return (self.x, self.y)


def main(page: ft.Page):
    page.title = "Image Transformation Tool"
    page.scroll = "auto"
    page.horizontal_alignment = "center"
    page.vertical_alignment = "center"

    # state
    src_img_orig = None
    dst_img_orig = None
    src_img_disp = None
    dst_img_disp = None
    src_points: list[Point] = []
    dst_points: list[Point] = []
    
    src_zoom = 1.0
    dst_zoom = 1.0
    src_pan_x, src_pan_y = 0.0, 0.0
    dst_pan_x, dst_pan_y = 0.0, 0.0
    is_panning_image = False
    
    auto_calculate_enabled = True

    # размеры контейнеров
    disp_w, disp_h = int(page.width / 2.5), int(page.height / 1.5)
    
    # controls
    src_image = ft.Image(src_base64=cv2_to_base64(make_black_image(disp_w, disp_h)), fit=ft.ImageFit.NONE)
    dst_image = ft.Image(src_base64=cv2_to_base64(make_black_image(disp_w, disp_h)), fit=ft.ImageFit.NONE)
    result_view = ft.Image(src_base64=cv2_to_base64(make_black_image(disp_w, disp_h)), width=disp_w, height=disp_h)
    
    src_stack = ft.Stack([src_image], width=disp_w, height=disp_h, clip_behavior=ft.ClipBehavior.HARD_EDGE)
    dst_stack = ft.Stack([dst_image], width=disp_w, height=disp_h, clip_behavior=ft.ClipBehavior.HARD_EDGE)

    # Визуальный разделитель
    split_line = ft.Container(
        width=2,
        height=disp_h,
        bgcolor=ft.Colors.RED,
        left=0,
        visible=False
    )
    # Маркер для перетаскивания
    split_handle = ft.Container(
        width=16,
        height=30,
        bgcolor=ft.Colors.RED,
        border_radius=ft.border_radius.all(5),
        visible=False
    )
    result_stack = ft.Stack([result_view, split_line, split_handle], width=disp_w, height=disp_h)

    transform_mode = ft.Dropdown(
        options=[ft.dropdown.Option("affine"), ft.dropdown.Option("perspective")],
        value="affine",
        width=150,
        on_change=lambda _: update_result() if auto_calculate_enabled else None
    )

    alpha_slider = ft.Slider(min=0, max=1, divisions=100, label="Наложение: {value}", on_change=lambda _: update_result() if auto_calculate_enabled else None)
    split_slider = ft.Slider(min=0, max=1, divisions=100, label="Разделение: {value}", on_change=lambda _: update_result())
    auto_calculate_checkbox = ft.Checkbox(label="Авто-пересчет", value=True, on_change=lambda _: update_result() if _.control.value else None)

    status = ft.Text("Загрузите изображения")

    # вспомогательные mappers (display coords -> original image coords)
    def map_to_orig(pt: Point, img_orig, zoom_level, pan_x, pan_y):
        if img_orig is None:
            return pt
        h_o, w_o = img_orig.shape[:2]
        w_d, h_d = disp_w, disp_h
        
        # Пересчитываем координаты экрана в координаты масштабированного и сдвинутого изображения
        # Затем масштабируем до исходных размеров
        sx = w_o / (disp_w * zoom_level)
        sy = h_o / (disp_h * zoom_level)
        
        return Point((pt.x - pan_x) * sx, (pt.y - pan_y) * sy)

    def map_to_disp(pt: Point, img_orig, zoom_level, pan_x, pan_y):
        if img_orig is None:
            return pt
        h_o, w_o = img_orig.shape[:2]
        w_d, h_d = disp_w, disp_h
        
        # Масштабируем исходные координаты до размера отображаемого изображения
        # Затем применяем сдвиг
        sx = (disp_w * zoom_level) / w_o
        sy = (disp_h * zoom_level) / h_o

        return Point(pt.x * sx + pan_x, pt.y * sy + pan_y)

    # отрисовка точек: контуры (кольцо) + центральная точка + номер
    def redraw_points():
        # Очищаем только точки, изображения остаются на месте
        for ctrl in list(src_stack.controls)[1:]: src_stack.controls.remove(ctrl)
        for ctrl in list(dst_stack.controls)[1:]: dst_stack.controls.remove(ctrl)

        if src_img_disp is not None:
            for i, p in enumerate(src_points, 1):
                x, y = map_to_disp(p, src_img_orig, src_zoom, src_pan_x, src_pan_y).to_tuple()
                src_stack.controls.append(ft.Container(width=POINT_RADIUS*2, height=POINT_RADIUS*2, left=x-POINT_RADIUS, top=y-POINT_RADIUS,
                    border=ft.border.all(2, "red"), border_radius=POINT_RADIUS))
                src_stack.controls.append(ft.Container(width=4, height=4, left=x-2, top=y-2, border_radius=2, bgcolor="red"))
                src_stack.controls.append(ft.Text(str(i), left=x+POINT_RADIUS, top=y-POINT_RADIUS, size=12, color="red"))

        if dst_img_disp is not None:
            for i, p in enumerate(dst_points, 1):
                x, y = map_to_disp(p, dst_img_orig, dst_zoom, dst_pan_x, dst_pan_y).to_tuple()
                dst_stack.controls.append(ft.Container(width=POINT_RADIUS*2, height=POINT_RADIUS*2, left=x-POINT_RADIUS, top=y-POINT_RADIUS,
                    border=ft.border.all(2, "blue"), border_radius=POINT_RADIUS))
                dst_stack.controls.append(ft.Container(width=4, height=4, left=x-2, top=y-2, border_radius=2, bgcolor="blue"))
                dst_stack.controls.append(ft.Text(str(i), left=x+POINT_RADIUS, top=y-POINT_RADIUS, size=12, color="blue"))

        page.update()

    # preview area near cursor
    preview_img_ctrl = ft.Container(
        width=PREVIEW_SIZE,
        height=PREVIEW_SIZE,
        visible=False,
        bgcolor="white",
        border_radius=PREVIEW_SIZE/2,
        border=ft.border.all(2, ft.Colors.BLACK),
        clip_behavior=ft.ClipBehavior.HARD_EDGE
    )
    page.overlay.append(preview_img_ctrl)

    def make_preview(img_orig, x, y, zoom, pan_x, pan_y):
        h, w = img_orig.shape[:2]
        r = int(PREVIEW_SIZE / 2 / PREVIEW_ZOOM / zoom)
        
        orig_x, orig_y = map_to_orig(Point(x, y), img_orig, zoom, pan_x, pan_y).to_tuple()

        x0 = max(0, int(orig_x)-r)
        y0 = max(0, int(orig_y)-r)
        x1 = min(w, int(orig_x)+r)
        y1 = min(h, int(orig_y)+r)
        crop = img_orig[y0:y1, x0:x1]

        if crop.size == 0:
            return None
        up = cv2.resize(crop, (PREVIEW_SIZE, PREVIEW_SIZE), interpolation=cv2.INTER_NEAREST)
        cx, cy = up.shape[1]//2, up.shape[0]//2
        cv2.line(up, (cx, 0), (cx, up.shape[0]), (0,0,255), 1)
        cv2.line(up, (0, cy), (up.shape[1], cy), (0,0,255), 1)
        return up

    def show_preview(img_orig, x, y, zoom, pan_x, pan_y):
        if img_orig is None:
            preview_img_ctrl.visible = False
            page.update()
            return
        img = make_preview(img_orig, x, y, zoom, pan_x, pan_y)
        if img is None:
            preview_img_ctrl.visible = False
            page.update()
            return
        preview_img_ctrl.content = ft.Image(src_base64=cv2_to_base64(img), width=PREVIEW_SIZE, height=PREVIEW_SIZE)
        preview_img_ctrl.left = x + 20
        preview_img_ctrl.top = y + 20
        preview_img_ctrl.visible = True
        page.update()

    # Универсальные обработчики для src/dst
    drag_idx = None
    drag_side = None

    def get_side_vars(side):
        if side == 'src':
            return src_img_orig, src_img_disp, src_points, src_zoom, src_pan_x, src_pan_y, src_image
        else:
            return dst_img_orig, dst_img_disp, dst_points, dst_zoom, dst_pan_x, dst_pan_y, dst_image

    def on_hover(e: ft.HoverEvent, side):
        img_orig, _, _, zoom, pan_x, pan_y, _ = get_side_vars(side)
        x = e.local_x if side == 'src' else e.local_x + disp_w
        show_preview(img_orig, x, e.local_y, zoom, pan_x, pan_y)

    def on_pan_start(e: ft.DragStartEvent, side):
        nonlocal drag_idx, drag_side, is_panning_image
        img_orig, _, points, zoom, pan_x, pan_y, _ = get_side_vars(side)
        best = None
        best_d = 1e9
        for i, p in enumerate(points):
            disp_p = map_to_disp(p, img_orig, zoom, pan_x, pan_y)
            d = (disp_p.x - e.local_x)**2 + (disp_p.y - e.local_y)**2
            if d < best_d:
                best_d = d
                best = i
        if best is not None and best_d <= (POINT_RADIUS*2)**2:
            drag_idx = best
            drag_side = side
            is_panning_image = False
        else:
            is_panning_image = True
            drag_idx = None

    def on_pan_update(e: ft.DragUpdateEvent):
        nonlocal drag_idx, drag_side, src_pan_x, src_pan_y, dst_pan_x, dst_pan_y, is_panning_image
        if drag_side is None:
            return
        img_orig, _, points, zoom, pan_x, pan_y, image = get_side_vars(drag_side)
        if is_panning_image:
            if drag_side == 'src':
                src_pan_x += e.delta_x
                src_pan_y += e.delta_y
                if src_img_orig is not None:
                    max_pan_x = disp_w * (src_zoom - 1)
                    max_pan_y = disp_h * (src_zoom - 1)
                    src_pan_x = max(min(src_pan_x, max_pan_x), -max_pan_x)
                    src_pan_y = max(min(src_pan_y, max_pan_y), -max_pan_y)
                src_image.left = src_pan_x
                src_image.top = src_pan_y
            else:
                dst_pan_x += e.delta_x
                dst_pan_y += e.delta_y
                if dst_img_orig is not None:
                    max_pan_x = disp_w * (dst_zoom - 1)
                    max_pan_y = disp_h * (dst_zoom - 1)
                    dst_pan_x = max(min(dst_pan_x, max_pan_x), -max_pan_x)
                    dst_pan_y = max(min(dst_pan_y, max_pan_y), -max_pan_y)
                dst_image.left = dst_pan_x
                dst_image.top = dst_pan_y
        elif drag_idx is not None:
            if drag_side == 'src':
                src_points[drag_idx] = map_to_orig(Point(e.local_x, e.local_y), src_img_orig, src_zoom, src_pan_x, src_pan_y)
            else:
                dst_points[drag_idx] = map_to_orig(Point(e.local_x, e.local_y), dst_img_orig, dst_zoom, dst_pan_x, dst_pan_y)
        else:
            return
        redraw_points()
        if auto_calculate_enabled: update_result()

    def on_pan_end(e: ft.DragEndEvent):
        nonlocal drag_idx, drag_side, is_panning_image
        drag_idx = None
        drag_side = None
        is_panning_image = False

    def on_scroll(e: ft.ScrollEvent, side):
        nonlocal src_zoom, src_pan_x, src_pan_y, dst_zoom, dst_pan_x, dst_pan_y
        if side == 'src':
            old_zoom = src_zoom
            src_zoom += e.scroll_delta_y * DEFAULT_ZOOM_STEP
            src_zoom = max(DEFAULT_ZOOM_MIN, min(DEFAULT_ZOOM_MAX, src_zoom))
            if old_zoom != src_zoom:
                src_pan_x -= (e.local_x - src_pan_x) * (src_zoom/old_zoom - 1)
                src_pan_y -= (e.local_y - src_pan_y) * (src_zoom/old_zoom - 1)
            src_image.width = disp_w * src_zoom
            src_image.height = disp_h * src_zoom
            src_image.left = src_pan_x
            src_image.top = src_pan_y
        else:
            old_zoom = dst_zoom
            dst_zoom += e.scroll_delta_y * DEFAULT_ZOOM_STEP
            dst_zoom = max(DEFAULT_ZOOM_MIN, min(DEFAULT_ZOOM_MAX, dst_zoom))
            if old_zoom != dst_zoom:
                dst_pan_x -= (e.local_x - dst_pan_x) * (dst_zoom/old_zoom - 1)
                dst_pan_y -= (e.local_y - dst_pan_y) * (dst_zoom/old_zoom - 1)
            dst_image.width = disp_w * dst_zoom
            dst_image.height = disp_h * dst_zoom
            dst_image.left = dst_pan_x
            dst_image.top = dst_pan_y
        redraw_points()
        if auto_calculate_enabled: update_result()
        page.update()

    def on_tap(e: ft.TapEvent, side):
        img_orig, _, points, zoom, pan_x, pan_y, _ = get_side_vars(side)
        if img_orig is None: return
        p = map_to_orig(Point(e.local_x, e.local_y), img_orig, zoom, pan_x, pan_y)
        # Проверка: точка должна быть внутри изображения
        h, w = img_orig.shape[:2]
        if 0 <= p.x < w and 0 <= p.y < h:
            if side == 'src' and len(src_points) <= len(dst_points):
                src_points.append(p)
                status.value = f"Точка #{len(src_points)} добавлена на источник"
            elif side == 'dst' and len(dst_points) < len(src_points):
                dst_points.append(p)
                status.value = f"Точка #{len(dst_points)} добавлена на цель"
            redraw_points()
            if auto_calculate_enabled: update_result()
            page.update()

    src_gesture = ft.GestureDetector(
        content=src_stack,
        on_pan_start=lambda e: on_pan_start(e, 'src'),
        on_pan_update=on_pan_update,
        on_pan_end=on_pan_end,
        on_hover=lambda e: on_hover(e, 'src'),
        on_scroll=lambda e: on_scroll(e, 'src'),
        on_tap_down=lambda e: on_tap(e, 'src')
    )
    dst_gesture = ft.GestureDetector(
        content=dst_stack,
        on_pan_start=lambda e: on_pan_start(e, 'dst'),
        on_pan_update=on_pan_update,
        on_pan_end=on_pan_end,
        on_hover=lambda e: on_hover(e, 'dst'),
        on_scroll=lambda e: on_scroll(e, 'dst'),
        on_tap_down=lambda e: on_tap(e, 'dst')
    )

    # Drag-and-drop для линии-разделителя, теперь привязан к общей области
    dragging_split_line = False
    def on_result_pan_start(e: ft.DragStartEvent):
        nonlocal dragging_split_line
        split_x = disp_w * split_slider.value
        if abs(e.local_x - split_x) < 20:
            dragging_split_line = True
        else:
            dragging_split_line = False

    def on_result_pan_update(e: ft.DragUpdateEvent):
        nonlocal dragging_split_line
        if dragging_split_line:
            new_split_value = max(0.0, min(1.0, e.local_x / disp_w))
            split_slider.value = new_split_value
            update_result()

    def on_result_pan_end(e: ft.DragEndEvent):
        nonlocal dragging_split_line
        dragging_split_line = False

    result_stack_gesture = ft.GestureDetector(
        content=result_stack,
        on_pan_start=on_result_pan_start,
        on_pan_update=on_result_pan_update,
        on_pan_end=on_result_pan_end,
    )

    # вычисление трансформации
    warped_cache = None
    def compute_transform_matrix():
        if src_img_orig is None or dst_img_orig is None:
            return None, None
        if len(src_points) != len(dst_points) or len(src_points) < 3:
            return None, None

        src_pts = np.array([p.to_tuple() for p in src_points], dtype=np.float32)
        dst_pts = np.array([p.to_tuple() for p in dst_points], dtype=np.float32)

        exact_M = None
        approx_M = None

        try:
            if transform_mode.value == 'affine' and len(src_pts) >= 3:
                exact_M = cv2.getAffineTransform(src_pts[:3], dst_pts[:3])
            elif transform_mode.value == 'perspective' and len(src_pts) >= 4:
                exact_M = cv2.getPerspectiveTransform(src_pts[:4], dst_pts[:4])
        except Exception:
            pass

        try:
            if transform_mode.value == 'perspective' and len(src_pts) >= 4:
                H, _ = cv2.findHomography(src_pts, dst_pts, method=cv2.RANSAC)
                approx_M = H
            elif transform_mode.value == 'affine' and len(src_pts) >= 3:
                A, b = [], []
                for (x, y), (u, v) in zip(src_pts, dst_pts):
                    A.append([x, y, 0, 0, 1, 0])
                    A.append([0, 0, x, y, 0, 1])
                    b.append(u)
                    b.append(v)
                A = np.array(A)
                b = np.array(b)
                x, *_ = np.linalg.lstsq(A, b, rcond=None)
                approx_M = np.array([[x[0], x[1], x[4]], [x[2], x[3], x[5]]], dtype=np.float64)
        except Exception:
            pass

        return exact_M, approx_M

    def update_result(e=None):
        nonlocal warped_cache
        exact_M, approx_M = compute_transform_matrix()
        
        split_line.visible = False
        split_handle.visible = False
        if exact_M is None and approx_M is None:
            result_view.src_base64 = cv2_to_base64(make_black_image(disp_w, disp_h))
            page.update()
            return

        M = approx_M if approx_M is not None else exact_M
        if M is None:
            result_view.src_base64 = cv2_to_base64(make_black_image(disp_w, disp_h))
            page.update()
            return

        h_dst, w_dst = dst_img_orig.shape[:2]
        if M.shape == (2, 3):
            warped_full = cv2.warpAffine(src_img_orig, M, (w_dst, h_dst))
        else:
            warped_full = cv2.warpPerspective(src_img_orig, M, (w_dst, h_dst))

        warped_disp = cv2.resize(warped_full, (disp_w, disp_h), interpolation=cv2.INTER_AREA)
        warped_cache = warped_disp

        alpha = alpha_slider.value if alpha_slider.value is not None else 0.5
        if dst_img_disp is not None:
            blended = cv2.addWeighted(warped_disp, float(alpha), dst_img_disp, float(1 - alpha), 0)
        else:
            blended = warped_disp

        split = split_slider.value if split_slider.value is not None else 0.0
        if split and 0.0 < split < 1.0 and src_img_disp is not None:
            sx = int(disp_w * split)
            left = cv2.resize(src_img_orig, (disp_w, disp_h), interpolation=cv2.INTER_AREA)
            right = blended.copy()
            composite = np.zeros_like(blended)
            composite[:, :sx] = left[:, :sx]
            composite[:, sx:] = right[:, sx:]
            split_line.visible = True
            split_line.left = sx
            split_handle.visible = True
            split_handle.left = sx - split_handle.width / 2
            split_handle.top = disp_h / 2 - split_handle.height / 2
        else:
            composite = blended
            split_line.visible = False
            split_handle.visible = False

        result_view.src_base64 = cv2_to_base64(composite)
        page.update()

    def clear_points(e):
        src_points.clear()
        dst_points.clear()
        redraw_points()
        status.value = "Точки сброшены"
        if auto_calculate_enabled: update_result()
        page.update()

    # выбор файлов
    def pick_src_file(e: ft.FilePickerResultEvent):
        nonlocal src_img_orig, src_img_disp, src_zoom, src_pan_x, src_pan_y
        if e.files:
            path = e.files[0].path
            src_img_orig = load_image(path)
            h_orig, w_orig = src_img_orig.shape[:2]

            src_zoom = min(disp_w / w_orig, disp_h / h_orig)
            src_image.width = w_orig * src_zoom
            src_image.height = h_orig * src_zoom
            src_pan_x = (disp_w - src_image.width) / 2
            src_pan_y = (disp_h - src_image.height) / 2
            src_image.left = src_pan_x
            src_image.top = src_pan_y
            
            src_image.src_base64 = cv2_to_base64(src_img_orig)
            status.value = f"Источник загружен: {path}"
            redraw_points()
            if auto_calculate_enabled: update_result()
            page.update()

    def pick_dst_file(e: ft.FilePickerResultEvent):
        nonlocal dst_img_orig, dst_img_disp, dst_zoom, dst_pan_x, dst_pan_y
        if e.files:
            path = e.files[0].path
            dst_img_orig = load_image(path)
            h_orig, w_orig = dst_img_orig.shape[:2]
            
            dst_zoom = min(disp_w / w_orig, disp_h / h_orig)
            dst_image.width = w_orig * dst_zoom
            dst_image.height = h_orig * dst_zoom
            dst_pan_x = (disp_w - dst_image.width) / 2
            dst_pan_y = (disp_h - dst_image.height) / 2
            dst_image.left = dst_pan_x
            dst_image.top = dst_pan_y
            
            dst_image.src_base64 = cv2_to_base64(dst_img_orig)
            status.value = f"Цель загружена: {path}"
            redraw_points()
            if auto_calculate_enabled: update_result()
            page.update()

    file_picker_src = ft.FilePicker(on_result=pick_src_file)
    file_picker_dst = ft.FilePicker(on_result=pick_dst_file)
    page.overlay.append(file_picker_src)
    page.overlay.append(file_picker_dst)

    undo_btn = ft.ElevatedButton("Отменить последнюю", on_click=lambda e: (src_points.pop() if src_points and (not dst_points or len(src_points)>len(dst_points)) else dst_points.pop(), redraw_points()))
    calculate_btn = ft.ElevatedButton("Вычислить трансформацию", on_click=update_result)
    
    page.add(
        ft.Row([src_gesture, dst_gesture, result_stack_gesture], expand=True),
        ft.Row([
            transform_mode, 
            ft.Column([
                auto_calculate_checkbox,
                calculate_btn
            ]),
            undo_btn,
            ft.ElevatedButton("Выбрать источник", on_click=lambda _: file_picker_src.pick_files(allow_multiple=False)),
            ft.ElevatedButton("Выбрать цель", on_click=lambda _: file_picker_dst.pick_files(allow_multiple=False)),
            ft.Column([ft.Text("Наложение (alpha)"), alpha_slider, ft.Text("Разделение (split)"), split_slider])
        ]),
        status
    )

    update_result()


if __name__ == "__main__":
    ft.app(target=main)
