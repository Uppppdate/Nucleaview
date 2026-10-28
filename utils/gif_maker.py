import imageio
import numpy as np

def save_animation(frames, filename, fps=10):
    """
    Сохранить список QImage-кадров в GIF.
    frames: список QImage (RGBA).
    """
    images = []
    for frame in frames:
        ptr = frame.bits()
        ptr.setsize(frame.byteCount())
        arr = np.frombuffer(ptr, np.uint8).reshape((frame.height(), frame.width(), 4))
        images.append(arr)
    imageio.mimsave(filename, images, fps=fps)
