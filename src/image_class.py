import flet as ft


class ImageClass(ft.GestureDetector):
    def __init__(self, src, disp_w, disp_h, **kwargs):
        super().__init__(**kwargs)
        # Image properties
        self.disp_w = disp_w
        self.disp_h = disp_h
        self.zoom = 1.0
        self.pan_x = 0.0
        self.pan_y = 0.0
        self.middle_mouse_down = False
        self.last_pan_x = 0.0
        self.last_pan_y = 0.0

        # Create image widget
        self.image = ft.Image(
            src=src,
            fit=ft.ImageFit.CONTAIN,
            repeat=ft.ImageRepeat.NO_REPEAT,
        )

        # Create container with styled border and shadow
        self.content = ft.Container(
            content=ft.Stack(
                [self.image],
                clip_behavior=ft.ClipBehavior.HARD_EDGE
            ),
            width=disp_w,
            height=disp_h,
            border=ft.Border(
                left=ft.BorderSide(2, ft.Colors.BLUE_500),
                right=ft.BorderSide(2, ft.Colors.BLUE_500),
                top=ft.BorderSide(2, ft.Colors.BLUE_500),
                bottom=ft.BorderSide(2, ft.Colors.BLUE_500),
            ),
            border_radius=ft.border_radius.all(8),
            shadow=ft.BoxShadow(
                spread_radius=1,
                blur_radius=5,
                color=ft.colors.BLUE_GREY_300,
                offset=ft.Offset(0, 2),
                blur_style=ft.ShadowBlurStyle.NORMAL
            ),
            clip_behavior=ft.ClipBehavior.HARD_EDGE
        )

        # Set up event handlers
        # self.on_scroll = self.on_scroll
        # self.on_tap_down = self.on_mouse_down
        # self.on_tap_up = self.on_mouse_up
        # self.on_pan_update = self.on_pan_update

        # Initialize image size
        self.update_image_size()

    def update_image_size(self):
        """Update image size and position based on zoom level."""
        # Assume initial image size is equal to display size (adjust if needed)
        initial_width = self.disp_w
        initial_height = self.disp_h
        self.image.width = initial_width * self.zoom
        self.image.height = initial_height * self.zoom
        self.image.left = self.pan_x
        self.image.top = self.pan_y
        if hasattr(self, 'page'):
            self.page.update()

    def on_scroll(self, e: ft.ScrollEvent):
        """Handle mouse wheel scroll to zoom image."""
        if not self.image.src:
            return

        old_zoom = self.zoom
        # Update zoom level
        self.zoom += e.scroll_delta_y * -0.001  # Negative to make scroll-up zoom in
        min_zoom = min(self.disp_w / self.image.width, self.disp_h / self.image.height) if self.image.width and self.image.height else 0.1
        self.zoom = max(min_zoom, min(10.0, self.zoom))

        # Adjust panning to keep cursor point fixed
        if old_zoom != self.zoom:
            cursor_x = e.local_x
            cursor_y = e.local_y
            img_x = (cursor_x - self.pan_x) / old_zoom
            img_y = (cursor_y - self.pan_y) / old_zoom
            self.pan_x = cursor_x - img_x * self.zoom
            self.pan_y = cursor_y - img_y * self.zoom

            # Restrict panning
            max_pan_x = max(0, (self.image.width * self.zoom - self.disp_w) / 2)
            max_pan_y = max(0, (self.image.height * self.zoom - self.disp_h) / 2)
            self.pan_x = max(min(self.pan_x, max_pan_x), -max_pan_x)
            self.pan_y = max(min(self.pan_y, max_pan_y), -max_pan_y)

            # Update image size and position
            self.update_image_size()

    def on_tap_down(self, e: ft.TapEvent):
        """Handle mouse button press to start panning."""
        print(f"Mouse down: button={e.button}, local_x={e.local_x}, local_y={e.local_y}")  # Debugging
        if e.button == ft.MouseButton.MIDDLE:
            self.middle_mouse_down = True
            self.last_pan_x = e.local_x
            self.last_pan_y = e.local_y

    def on_tap_up(self, e: ft.TapEvent):
        """Handle mouse button release to stop panning."""
        print(f"Mouse up: button={e.button}")  # Debugging
        if e.button == ft.MouseButton.MIDDLE:
            self.middle_mouse_down = False

    def on_pan_update(self, e: ft.DragUpdateEvent):
        """Handle panning with middle mouse button."""
        if not self.middle_mouse_down or not self.image.src:
            return

        # Calculate delta from last position
        delta_x = e.local_x - self.last_pan_x
        delta_y = e.local_y - self.last_pan_y

        # Update panning
        self.pan_x += delta_x
        self.pan_y += delta_y

        # Restrict panning
        max_pan_x = max(0, (self.image.width * self.zoom - self.disp_w) / 2)
        max_pan_y = max(0, (self.image.height * self.zoom - self.disp_h) / 2)
        self.pan_x = max(min(self.pan_x, max_pan_x), -max_pan_x)
        self.pan_y = max(min(self.pan_y, max_pan_y), -max_pan_y)

        # Update image position
        self.image.left = self.pan_x
        self.image.top = self.pan_y
        self.last_pan_x = e.local_x
        self.last_pan_y = e.local_y
        if hasattr(self, 'page'):
            self.page.update()

    def did_mount(self):
        """Store page reference after widget is mounted."""
        self.page = self.page
        self.update_image_size()


class ImageWithButton(ft.Column):
    def __init__(self, disp_w, disp_h, **kwargs):
        super().__init__(**kwargs)
        self.image_class = ImageClass(src=None, disp_w=disp_w, disp_h=disp_h)
        file_picker_src = ft.FilePicker(on_result=self.pick_src_file)
        self.button = ft.ElevatedButton("Load Image", on_click=self.on_button_click)
        self.controls = [self.image_class, self.button]

    def pick_src_file(self, e: ft.FilePickerResultEvent):
        if e.files:
            path = e.files[0].path
            self.image_class.image.src = path
            self.image_class.update_image_size()
            # src_img_orig = load_image(path)
            # h_orig, w_orig = src_img_orig.shape[:2]

            # src_zoom = min(disp_w / w_orig, disp_h / h_orig)
            # src_image.width = w_orig * src_zoom
            # src_image.height = h_orig * src_zoom
            # src_pan_x = (disp_w - src_image.width) / 2
            # src_pan_y = (disp_h - src_image.height) / 2
            # src_image.left = src_pan_x
            # src_image.top = src_pan_y
            
            # src_image.src_base64 = cv2_to_base64(src_img_orig)
            # status.value = f"Источник загружен: {path}"
            # redraw_points()
            # if auto_calculate_enabled: update_result()
            # page.update()        

    def on_button_click(self, e):
        print("Button clicked!")
