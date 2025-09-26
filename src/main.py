import flet as ft
import cv2
import numpy as np
import base64

POINT_RADIUS = 8
PREVIEW_SIZE = 120
PREVIEW_ZOOM = 3


# Вспомогательные функции
def cv2_to_base64(img):
    _, buf = cv2.imencode(".jpg", img)
    b64_str = base64.b64encode(buf).decode("utf-8")
    return b64_str

def load_image(path: str):
    img = cv2.imread(path)
    if img is None:
        raise ValueError(f"Не удалось загрузить изображение {path}")
    return img

def make_black_image(w, h):
    return np.zeros((h, w, 3), dtype=np.uint8)

class Point:
    def __init__(self, x, y):
        self.x = float(x)
        self.y = float(y)

    def to_tuple(self):
        return (self.x, self.y)

def main(page: ft.Page):
    page.title = "Image Transformation Tool"
    page.scroll = "auto"
    page.horizontal_alignment = ft.CrossAxisAlignment.START
    page.vertical_alignment = ft.MainAxisAlignment.CENTER
    middle_mouse_down = False
    last_pan_x = 0.0
    last_pan_y = 0.0    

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
    src_image = ft.Image(src_base64=cv2_to_base64(make_black_image(disp_w, disp_h)), fit=ft.ImageFit.CONTAIN)
    dst_image = ft.Image(src_base64=cv2_to_base64(make_black_image(disp_w, disp_h)), fit=ft.ImageFit.CONTAIN)
    result_view = ft.Image(src_base64=cv2_to_base64(make_black_image(disp_w, disp_h)), width=disp_w, height=disp_h, fit=ft.ImageFit.NONE)
    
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
        src_stack.controls = [src_image]
        dst_stack.controls = [dst_image]

        if src_img_orig is not None:
            for i, p in enumerate(src_points, 1):
                x, y = map_to_disp(p, src_img_orig, src_zoom, src_pan_x, src_pan_y).to_tuple()
                src_stack.controls.append(ft.Container(width=POINT_RADIUS*2, height=POINT_RADIUS*2, left=x-POINT_RADIUS, top=y-POINT_RADIUS,
                    border=ft.border.all(2, "red"), border_radius=POINT_RADIUS))
                src_stack.controls.append(ft.Container(width=4, height=4, left=x-2, top=y-2, border_radius=2, bgcolor="red"))
                src_stack.controls.append(ft.Text(str(i), left=x+POINT_RADIUS, top=y-POINT_RADIUS, size=12, color="red"))

        if dst_img_orig is not None:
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

    def show_preview(img_orig, local_x, local_y, zoom, pan_x, pan_y):
        if img_orig is None:
            preview_img_ctrl.visible = False
            page.update()
            return
        img = make_preview(img_orig, local_x, local_y, zoom, pan_x, pan_y)
        if img is None:
            preview_img_ctrl.visible = False
            page.update()
            return
        preview_img_ctrl.content = ft.Image(src_base64=cv2_to_base64(img), width=PREVIEW_SIZE, height=PREVIEW_SIZE, fit=ft.ImageFit.NONE)
        # Position preview near cursor, ensuring it stays on screen
        preview_img_ctrl.left = min(max(local_x + 20, 0), page.width - PREVIEW_SIZE)
        preview_img_ctrl.top = min(max(local_y + 20, 0), page.height - PREVIEW_SIZE)
        preview_img_ctrl.visible = True
        page.update()

    def on_src_hover(e: ft.HoverEvent):
        show_preview(src_img_orig, e.local_x, e.local_y, src_zoom, src_pan_x, src_pan_y)

    def on_dst_hover(e: ft.HoverEvent):
        show_preview(dst_img_orig, e.local_x, e.local_y, dst_zoom, dst_pan_x, dst_pan_y)
    
    # Drag-and-drop логика для точек
    drag_idx = None
    drag_side = None

    def on_src_pan_start(e: ft.DragStartEvent):
        nonlocal drag_idx, drag_side, is_panning_image
        best = None
        best_d = 1e9
        for i, p in enumerate(src_points):
            disp_p = map_to_disp(p, src_img_orig, src_zoom, src_pan_x, src_pan_y)
            d = (disp_p.x - e.local_x)**2 + (disp_p.y - e.local_y)**2
            if d < best_d:
                best_d = d
                best = i
        if best is not None and best_d <= (POINT_RADIUS*2)**2:
            drag_idx = best
            drag_side = 'src'
            is_panning_image = False
        else:
            is_panning_image = True
            drag_idx = None

    def on_dst_pan_start(e: ft.DragStartEvent):
        nonlocal drag_idx, drag_side, is_panning_image
        best = None
        best_d = 1e9
        for i, p in enumerate(dst_points):
            disp_p = map_to_disp(p, dst_img_orig, dst_zoom, dst_pan_x, dst_pan_y)
            d = (disp_p.x - e.local_x)**2 + (disp_p.y - e.local_y)**2
            if d < best_d:
                best_d = d
                best = i
        if best is not None and best_d <= (POINT_RADIUS*2)**2:
            drag_idx = best
            drag_side = 'dst'
            is_panning_image = False
        else:
            is_panning_image = True
            drag_idx = None

    def on_pan_update(e: ft.DragUpdateEvent):
        nonlocal drag_idx, drag_side, src_pan_x, src_pan_y, dst_pan_x, dst_pan_y, is_panning_image
        if is_panning_image:
            if drag_side == 'src':
                src_pan_x += e.delta_x
                src_pan_y += e.delta_y
                # Ограничение панорамирования
                if src_img_orig is not None:
                    max_pan_x = disp_w * (src_zoom - 1)
                    max_pan_y = disp_h * (src_zoom - 1)
                    src_pan_x = max(min(src_pan_x, 0), -max_pan_x)
                    src_pan_y = max(min(src_pan_y, 0), -max_pan_y)
                src_image.left = src_pan_x
                src_image.top = src_pan_y
            elif drag_side == 'dst':
                dst_pan_x += e.delta_x
                dst_pan_y += e.delta_y
                if dst_img_orig is not None:
                    max_pan_x = disp_w * (dst_zoom - 1)
                    max_pan_y = disp_h * (dst_zoom - 1)
                    dst_pan_x = max(min(dst_pan_x, 0), -max_pan_x)
                    dst_pan_y = max(min(dst_pan_y, 0), -max_pan_y)
                dst_image.left = dst_pan_x
                dst_image.top = dst_pan_y
        elif drag_idx is not None:
            if drag_side == 'src':
                src_points[drag_idx] = map_to_orig(Point(e.local_x, e.local_y), src_img_orig, src_zoom, src_pan_x, src_pan_y)
            elif drag_side == 'dst':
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

    def on_src_scroll(e: ft.ScrollEvent):
        nonlocal src_zoom, src_pan_x, src_pan_y
        if src_img_orig is None:
            return

        # Original image dimensions
        h_o, w_o = src_img_orig.shape[:2]
        min_zoom = min(disp_w / w_o, disp_h / h_o)
        old_zoom = src_zoom

        # Update zoom level
        src_zoom += e.scroll_delta_y * -0.001  # Adjust zoom based on scroll
        src_zoom = max(min_zoom, min(10.0, src_zoom))  # Clamp zoom

        # Only adjust panning if zoom changed
        if old_zoom != src_zoom:
            # Cursor position relative to the image container
            cursor_x = e.local_x
            cursor_y = e.local_y

            # Image coordinates under cursor before zoom
            img_x = (cursor_x - src_pan_x) / old_zoom
            img_y = (cursor_y - src_pan_y) / old_zoom

            # Adjust pan to keep the same image point under the cursor after zoom
            src_pan_x = cursor_x - img_x * src_zoom
            src_pan_y = cursor_y - img_y * src_zoom

            # Restrict panning to keep image within view
            max_pan_x = max(0, (w_o * src_zoom - disp_w) / 2)
            max_pan_y = max(0, (h_o * src_zoom - disp_h) / 2)
            src_pan_x = max(min(src_pan_x, max_pan_x), -max_pan_x)
            src_pan_y = max(min(src_pan_y, max_pan_y), -max_pan_y)

            # Update image size
            src_image.width = w_o * src_zoom
            src_image.height = h_o * src_zoom

        # Update image position
        src_image.left = src_pan_x
        src_image.top = src_pan_y

        # Redraw and update
        redraw_points()
        if auto_calculate_enabled:
            update_result()
        page.update()

    def on_dst_scroll(e: ft.ScrollEvent):
        nonlocal dst_zoom, dst_pan_x, dst_pan_y
        if dst_img_orig is None:
            return

        # Original image dimensions
        h_o, w_o = dst_img_orig.shape[:2]
        min_zoom = min(disp_w / w_o, disp_h / h_o)
        old_zoom = dst_zoom

        # Update zoom level
        dst_zoom += e.scroll_delta_y * -0.001  # Negative to make scroll-up zoom in
        dst_zoom = max(min_zoom, min(10.0, dst_zoom))  # Clamp zoom

        # Only adjust panning if zoom changed
        if old_zoom != dst_zoom:
            # Cursor position relative to the image container
            cursor_x = e.local_x
            cursor_y = e.local_y

            # Image coordinates under cursor before zoom
            img_x = (cursor_x - dst_pan_x) / old_zoom
            img_y = (cursor_y - dst_pan_y) / old_zoom

            # Adjust pan to keep the same image point under the cursor after zoom
            dst_pan_x = cursor_x - img_x * dst_zoom
            dst_pan_y = cursor_y - img_y * dst_zoom

            # Restrict panning to keep image within view
            max_pan_x = max(0, (w_o * dst_zoom - disp_w) / 2)
            max_pan_y = max(0, (h_o * dst_zoom - disp_h) / 2)
            dst_pan_x = max(min(dst_pan_x, max_pan_x), -max_pan_x)
            dst_pan_y = max(min(dst_pan_y, max_pan_y), -max_pan_y)

            # Update image size
            dst_image.width = w_o * dst_zoom
            dst_image.height = h_o * dst_zoom

        # Update image position
        dst_image.left = dst_pan_x
        dst_image.top = dst_pan_y

        # Redraw and update
        redraw_points()
        if auto_calculate_enabled:
            update_result()
        page.update()

    def on_src_tap(e: ft.TapEvent):
        if src_img_orig is None:
            return
        # Ensure coordinates are within the image bounds
        x = min(max(e.local_x, 0), disp_w)
        y = min(max(e.local_y, 0), disp_h)
        p = map_to_orig(Point(x, y), src_img_orig, src_zoom, src_pan_x, src_pan_y)
        src_points.append(p)
        status.value = f"Точка #{len(src_points)} добавлена на источник"
        redraw_points()
        if auto_calculate_enabled:
            update_result()
        page.update()

    def on_dst_tap(e: ft.TapEvent):
        if dst_img_orig is None:
            return
        # Ensure coordinates are within the image bounds
        x = min(max(e.local_x, 0), disp_w)
        y = min(max(e.local_y, 0), disp_h)
        p = map_to_orig(Point(x, y), dst_img_orig, dst_zoom, dst_pan_x, dst_pan_y)
        dst_points.append(p)
        status.value = f"Точка #{len(dst_points)} добавлена на цель"
        redraw_points()
        if auto_calculate_enabled:
            update_result()
        page.update()

    def on_mouse_down(e: ft.MouseButtonEvent):
        nonlocal middle_mouse_down, last_pan_x, last_pan_y
        if e.button == ft.MouseButton.MIDDLE:
            middle_mouse_down = True
            last_pan_x = e.local_x
            last_pan_y = e.local_y

    def on_mouse_up(e: ft.MouseButtonEvent):
        nonlocal middle_mouse_down
        if e.button == ft.MouseButton.MIDDLE:
            middle_mouse_down = False

    def on_pan_update(e: ft.PanUpdateEvent):
        nonlocal src_pan_x, src_pan_y, middle_mouse_down, last_pan_x, last_pan_y
        if not middle_mouse_down or src_img_orig is None:
            return

        # Calculate delta from last position
        delta_x = e.local_x - last_pan_x
        delta_y = e.local_y - last_pan_y

        # Update panning
        src_pan_x += delta_x
        src_pan_y += delta_y

        # Restrict panning
        h_o, w_o = src_img_orig.shape[:2]
        max_pan_x = max(0, (w_o * src_zoom - disp_w) / 2)
        max_pan_y = max(0, (h_o * src_zoom - disp_h) / 2)
        src_pan_x = max(min(src_pan_x, max_pan_x), -max_pan_x)
        src_pan_y = max(min(src_pan_y, max_pan_y), -max_pan_y)

        # Update image position
        src_image.left = src_pan_x
        src_image.top = src_pan_y

        # Update last position
        last_pan_x = e.local_x
        last_pan_y = e.local_y

        redraw_points()
        if auto_calculate_enabled:
            update_result()
        page.update()        

    src_gesture = ft.GestureDetector(
        content=src_stack,
        # on_pan_start=on_src_pan_start,
        # on_pan_update=on_pan_update,
        # on_pan_end=on_pan_end,
        on_hover=on_src_hover,
        on_scroll=on_src_scroll,
        on_tap_down=on_src_tap,
        on_mouse_down=on_mouse_down,
        on_mouse_up=on_mouse_up,
        on_pan_update=on_pan_update        
    )
    dst_gesture = ft.GestureDetector(
        content=dst_stack,
        # on_pan_start=on_dst_pan_start,
        # on_pan_update=on_pan_update,
        # on_pan_end=on_pan_end,
        on_hover=on_dst_hover,
        on_scroll=on_dst_scroll,
        on_tap_down=on_dst_tap,
        on_mouse_down=on_mouse_down,
        on_mouse_up=on_mouse_up,
        on_pan_update=on_pan_update             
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

        alpha = alpha_slider.value if alpha_slider.value is not None else 0.5
        blended = warped_disp
        if dst_img_disp is not None:
            blended = cv2.addWeighted(warped_disp, float(alpha), dst_img_disp, float(1 - alpha), 0)

        split = split_slider.value if split_slider.value is not None else 0.0
        composite = blended
        if 0.0 < split < 1.0 and dst_img_disp is not None:
            sx = int(disp_w * split)
            composite = np.zeros_like(blended)
            composite[:, :sx] = warped_disp[:, :sx]
            composite[:, sx:] = dst_img_disp[:, sx:]
            split_line.visible = True
            split_line.left = sx
            split_handle.visible = True
            split_handle.left = sx - split_handle.width / 2
            split_handle.top = disp_h / 2 - split_handle.height / 2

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
        nonlocal src_img_orig, src_zoom, src_pan_x, src_pan_y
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
            
            dst_img_disp = cv2.resize(dst_img_orig, (disp_w, disp_h), interpolation=cv2.INTER_AREA)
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

    undo_btn = ft.ElevatedButton("Отменить последнюю", on_click=lambda e: (src_points.pop() if src_points and (not dst_points or len(src_points)>len(dst_points)) else dst_points.pop(), redraw_points(), update_result() if auto_calculate_enabled else None, page.update()))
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