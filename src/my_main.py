import flet as ft
from image_class import ImageClass


# Example usage
def main(page: ft.Page):
    page.title = "Image Viewer"
    page.horizontal_alignment = ft.CrossAxisAlignment.CENTER
    page.vertical_alignment = ft.MainAxisAlignment.CENTER

    # Create ImageClass instance
    image_viewer = ImageClass(
        src="https://via.placeholder.com/800x600.png",  # Replace with your image path or URL
        disp_w=800,
        disp_h=600
    )

    page.add(image_viewer)
    page.update()


if __name__ == "__main__":
    ft.app(target=main)