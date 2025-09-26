import flet as ft
import numpy as np
from skimage import transform, img_as_float, img_as_ubyte
from skimage.io import imread
import cv2
from typing import List, Tuple, Optional

# Глобальные данные
keypoint_pairs: List[Tuple[float, float, float, float]] = []
current_selection_step = 0
pending_point = None
src_image_path: Optional[str] = None
dst_image_path: Optional[str] = None
src_image_np = None
dst_image_np = None
warped_dst_image_np = None
blended_image = None

# Текущий тип трансформации
current_transform_type = "piecewise-affine"  # по умолчанию


def main(page: ft.Page):
    page.title = "Редактор ключевых точек + трансформация с zoom/pan"
    page.padding = 20
    page.scroll = "adaptive"
    page.theme_mode = ft.ThemeMode.LIGHT

    # === Контейнеры для изображений с zoom/pan ===
    def create_zoomable_container(width=400, height=300):
        scale = 1.0
        offset_x = 0.0
        offset_y = 0.0
        is_panning = False
        start_pan_x = 0.0
        start_pan_y = 0.0

        stack = ft.Stack(width=width, height=height, clip_behavior=ft.ClipBehavior.NONE)
        content = ft.Container(width=width, height=height, bgcolor=ft.Colors.GREY_200, alignment=ft.alignment.center)

        def update_transform():
            content.transform = ft.Transform.scale(scale=scale) + ft.Transform.translate(offset_x, offset_y)
            page.update()

        def on_scroll(e: ft.ScrollEvent):
            nonlocal scale
            delta = e.scroll_delta_y
            if delta > 0:
                scale *= 1.1
            else:
                scale /= 1.1
            scale = max(0.1, min(scale, 5.0))
            update_transform()

        def on_secondary_tap_down(e: ft.TapEvent):
            nonlocal is_panning, start_pan_x, start_pan_y
            is_panning = True
            start_pan_x = e.local_x
            start_pan_y = e.local_y

        def on_secondary_tap_up(e: ft.TapEvent):
            nonlocal is_panning
            is_panning = False

        def on_pan_update(e: ft.DragUpdateEvent):
            nonlocal offset_x, offset_y, start_pan_x, start_pan_y
            if is_panning:
                dx = e.local_x - start_pan_x
                dy = e.local_y - start_pan_y
                offset_x += dx
                offset_y += dy
                start_pan_x = e.local_x
                start_pan_y = e.local_y
                update_transform()

        def reset_view():
            nonlocal scale, offset_x, offset_y
            scale = 1.0
            offset_x = 0.0
            offset_y = 0.0
            update_transform()

        stack.controls.append(content)
        gd = ft.GestureDetector(
            content=stack,
            on_scroll=on_scroll,
            on_secondary_tap_down=on_secondary_tap_down,
            on_secondary_tap_up=on_secondary_tap_up,
            on_pan_update=on_pan_update,
            drag_interval=10,
            pan_axis=ft.PanAxis.BOTH,
        )

        return gd, content, reset_view

    # Создаём контейнеры
    src_gd, src_content, src_reset = create_zoomable_container()
    dst_gd, dst_content, dst_reset = create_zoomable_container()
    result_gd, result_content, result_reset = create_zoomable_container()

    # Текстовые метки
    src_filename = ft.Text("Не выбрано", size=12, italic=True, color=ft.colors.GREY)
    dst_filename = ft.Text("Не выбрано", size=12, italic=True, color=ft.colors.GREY)

    # Обновление отображения точек
    def update_points_display():
        # Очистка
        src_content.content = None
        dst_content.content = None

        if src_image_path:
            src_img = ft.Image(src=src_image_path, fit=ft.ImageFit.CONTAIN)
            src_stack = ft.Stack(controls=[src_img])
            for i, (sx, sy, dx, dy) in enumerate(keypoint_pairs):
                src_marker = create_draggable_point(sx, sy, i, "src")
                src_stack.controls.append(src_marker)
            src_content.content = src_stack

        if dst_image_path:
            dst_img = ft.Image(src=dst_image_path, fit=ft.ImageFit.CONTAIN)
            dst_stack = ft.Stack(controls=[dst_img])
            for i, (sx, sy, dx, dy) in enumerate(keypoint_pairs):
                dst_marker = create_draggable_point(dx, dy, i, "dst")
                dst_stack.controls.append(dst_marker)
            dst_content.content = dst_stack

        page.update()

    def create_draggable_point(x, y, point_id, image_type):
        def on_drag_update(e: ft.DragUpdateEvent):
            if image_type == "src":
                keypoint_pairs[point_id] = (e.local_x, e.local_y, keypoint_pairs[point_id][2], keypoint_pairs[point_id][3])
            else:
                keypoint_pairs[point_id] = (keypoint_pairs[point_id][0], keypoint_pairs[point_id][1], e.local_x, e.local_y)
            update_points_display()

        return ft.Draggable(
            content=ft.Container(
                width=20,
                height=20,
                border_radius=10,
                bgcolor=ft.colors.RED,
                border=ft.border.all(2, ft.colors.WHITE),
            ),
            content_feedback=ft.Container(
                width=20,
                height=20,
                border_radius=10,
                bgcolor=ft.colors.RED_400,
            ),
            left=x - 10,
            top=y - 10,
            on_drag_update=on_drag_update,
        )

    # Обработка кликов по изображениям
    def on_image_click(e: ft.TapEvent, image_type: str):
        global current_selection_step, pending_point
        if not src_image_path or not dst_image_path:
            page.snack_bar = ft.SnackBar(ft.Text("Сначала загрузите оба изображения!"), open=True)
            page.update()
            return

        x, y = e.local_x, e.local_y
        if current_selection_step == 0:
            if image_type == "src":
                pending_point = (x, y)
                current_selection_step = 1
                status_text.value = "Теперь кликните на ЦЕЛЕВОМ изображении..."
                page.update()
            else:
                page.snack_bar = ft.SnackBar(ft.Text("Сначала выберите точку на ИСХОДНОМ!"), open=True)
        elif current_selection_step == 1:
            if image_type == "dst":
                if pending_point:
                    sx, sy = pending_point
                    keypoint_pairs.append((sx, sy, x, y))
                    pending_point = None
                    current_selection_step = 0
                    status_text.value = "Пара точек добавлена."
                    update_points_display()
                    update_table()
            else:
                page.snack_bar = ft.SnackBar(ft.Text("Теперь выберите точку на ЦЕЛЕВОМ!"), open=True)
            page.update()

    # Обновление таблицы
    def update_table():
        table_rows = []
        for i, (sx, sy, dx, dy) in enumerate(keypoint_pairs):
            table_rows.append(
                ft.DataRow(cells=[
                    ft.DataCell(ft.Text(str(i + 1))),
                    ft.DataCell(ft.Text(f"({sx:.1f}, {sy:.1f})")),
                    ft.DataCell(ft.Text(f"({dx:.1f}, {dy:.1f})")),
                ])
            )
        points_table.rows = table_rows
        page.update()

    # === Загрузка файлов ===
    src_file_picker = ft.FilePicker(on_result=on_src_file_picked)
    dst_file_picker = ft.FilePicker(on_result=on_dst_file_picked)
    page.overlay.extend([src_file_picker, dst_file_picker])

    def on_src_file_picked(e: ft.FilePickerResultEvent):
        global src_image_path, src_image_np
        if e.files:
            file = e.files[0]
            if file.name.lower().endswith(('.png', '.jpg', '.jpeg', '.bmp', '.gif')):
                src_image_path = file.path
                src_image_np = imread(src_image_path)
                src_filename.value = file.name
                src_filename.color = ft.colors.BLACK
                keypoint_pairs.clear()
                update_points_display()
                update_table()
                status_text.value = "Исходное изображение загружено."
        page.update()

    def on_dst_file_picked(e: ft.FilePickerResultEvent):
        global dst_image_path, dst_image_np
        if e.files:
            file = e.files[0]
            if file.name.lower().endswith(('.png', '.jpg', '.jpeg', '.bmp', '.gif')):
                dst_image_path = file.path
                dst_image_np = imread(dst_image_path)
                dst_filename.value = file.name
                dst_filename.color = ft.colors.BLACK
                keypoint_pairs.clear()
                update_points_display()
                update_table()
                if src_image_path:
                    status_text.value = "Оба изображения загружены."
        page.update()

    # === Применение трансформации ===
    def apply_transformation(e):
        global warped_dst_image_np, blended_image, current_transform_type

        if src_image_np is None or dst_image_np is None:
            page.snack_bar = ft.SnackBar(ft.Text("Изображения не загружены!"), open=True)
            return

        if len(keypoint_pairs) < 3:
            page.snack_bar = ft.SnackBar(ft.Text("Нужно минимум 3 пары точек!"), open=True)
            return

        # Проверка минимального числа точек для TPS
        if current_transform_type == "thin_plate_spline" and len(keypoint_pairs) < 6:
            page.snack_bar = ft.SnackBar(ft.Text("Для TPS нужно минимум 6 точек!"), open=True)
            return

        try:
            src = img_as_float(src_image_np)
            dst = img_as_float(dst_image_np)
            dst_resized = cv2.resize(dst, (src.shape[1], src.shape[0]), interpolation=cv2.INTER_LINEAR)

            src_points = np.array([[p[0], p[1]] for p in keypoint_pairs])
            dst_points = np.array([[p[2], p[3]] for p in keypoint_pairs])

            # Выбор трансформации
            if current_transform_type == "affine":
                tform = transform.estimate_transform('affine', dst_points, src_points)
            elif current_transform_type == "piecewise-affine":
                tform = transform.estimate_transform('piecewise-affine', dst_points, src_points)
            elif current_transform_type == "thin_plate_spline":
                tform = transform.estimate_transform('thin_plate_spline', dst_points, src_points)
            else:
                raise ValueError("Неизвестный тип трансформации")

            warped_dst = transform.warp(dst_resized, tform, output_shape=src.shape[:2])
            warped_dst_image_np = img_as_ubyte(warped_dst)
            blended_image = src.copy()

            update_blend(0.5)
            tabs.selected_index = 1
            result_reset()  # сброс zoom/pan в результате
            page.snack_bar = ft.SnackBar(ft.Text(f"Трансформация '{current_transform_type}' применена!"), open=True)

        except Exception as ex:
            page.snack_bar = ft.SnackBar(ft.Text(f"Ошибка: {str(ex)}"), open=True)

        page.update()

    # Обновление наложения
    def update_blend(alpha):
        global blended_image
        if src_image_np is None or warped_dst_image_np is None:
            return

        src = img_as_float(src_image_np)
        warped = img_as_float(warped_dst_image_np)
        blended = (1 - alpha) * src + alpha * warped
        blended_image = img_as_ubyte(np.clip(blended, 0, 1))

        from PIL import Image
        from io import BytesIO
        import base64

        pil_img = Image.fromarray(blended_image)
        buf = BytesIO()
        pil_img.save(buf, format="PNG")
        img_base64 = base64.b64encode(buf.getvalue()).decode("utf-8")
        img_url = f"data:image/png;base64,{img_base64}"

        result_content.content = ft.Image(src=img_url, fit=ft.ImageFit.CONTAIN)
        page.update()

    # === Выбор трансформации ===
    transform_dropdown = ft.Dropdown(
        label="Тип трансформации",
        value="piecewise-affine",
        options=[
            ft.dropdown.Option("affine", "Affine (3+ точек)"),
            ft.dropdown.Option("piecewise-affine", "Piecewise Affine (3+ точек, рекомендуется)"),
            ft.dropdown.Option("thin_plate_spline", "Thin Plate Spline (6+ точек, нелинейная)"),
        ],
        on_change=lambda e: setattr(page, 'current_transform_type', e.control.value) or globals().update({'current_transform_type': e.control.value})
    )

    # Слайдер
    blend_slider = ft.Slider(min=0, max=1, value=0.5, label="Смешивание: {value:.0%}", divisions=100, width=300, on_change=lambda e: update_blend(e.control.value))

    # Кнопки загрузки
    src_upload_btn = ft.ElevatedButton("Загрузить исходное", icon=ft.icons.UPLOAD_FILE, on_click=lambda _: src_file_picker.pick_files(file_type=ft.FilePickerFileType.IMAGE))
    dst_upload_btn = ft.ElevatedButton("Загрузить целевое", icon=ft.icons.UPLOAD_FILE, on_click=lambda _: dst_file_picker.pick_files(file_type=ft.FilePickerFileType.IMAGE))

    # Обёртки с обработкой кликов
    src_wrapper = ft.GestureDetector(content=src_gd.content, on_tap_down=lambda e: on_image_click(e, "src"), drag_interval=10)
    dst_wrapper = ft.GestureDetector(content=dst_gd.content, on_tap_down=lambda e: on_image_click(e, "dst"), drag_interval=10)

    # Заменяем контент в zoom-контейнерах
    src_gd.content = src_wrapper
    dst_gd.content = dst_wrapper

    # Таблица точек
    points_table = ft.DataTable(
        columns=[ft.DataColumn(ft.Text("№")), ft.DataColumn(ft.Text("Исходная")), ft.DataColumn(ft.Text("Целевая"))],
        rows=[]
    )

    # Кнопки сброса zoom/pan
    reset_src_btn = ft.TextButton("Сбросить вид", on_click=lambda _: src_reset())
    reset_dst_btn = ft.TextButton("Сбросить вид", on_click=lambda _: dst_reset())
    reset_result_btn = ft.TextButton("Сбросить вид", on_click=lambda _: result_reset())

    # Вкладки
    tabs = ft.Tabs(
        selected_index=0,
        tabs=[
            ft.Tab(
                text="Редактор точек",
                content=ft.Column([
                    ft.Row([transform_dropdown], alignment=ft.MainAxisAlignment.START),
                    ft.Row([
                        ft.Column([
                            ft.Text("Исходное", weight="bold"),
                            src_upload_btn,
                            src_filename,
                            src_gd,
                            reset_src_btn,
                        ], spacing=10),
                        ft.Column([
                            ft.Text("Целевое", weight="bold"),
                            dst_upload_btn,
                            dst_filename,
                            dst_gd,
                            reset_dst_btn,
                        ], spacing=10),
                    ], alignment=ft.MainAxisAlignment.SPACE_AROUND),
                    ft.Divider(),
                    ft.Text("Пары точек:", weight="bold"),
                    points_table,
                    ft.Divider(),
                    ft.ElevatedButton("Применить трансформацию", on_click=apply_transformation, icon=ft.icons.PLAY_ARROW),
                ], scroll=ft.ScrollMode.AUTO, spacing=20)
            ),
            ft.Tab(
                text="Результат",
                content=ft.Column([
                    ft.Text("Сравнение: исходное ←→ трансформированное", size=18, weight="bold"),
                    blend_slider,
                    result_gd,
                    reset_result_btn,
                ], alignment=ft.MainAxisAlignment.START, horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=20)
            ),
        ],
        expand=1,
    )

    status_text = ft.Text("Загрузите оба изображения", size=16, weight="bold")
    page.add(status_text, ft.Divider(), tabs)
    update_points_display()


ft.app(target=main)