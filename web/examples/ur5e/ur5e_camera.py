# Camera (com.robotraconteur.imaging.Camera)
# ==========================================
#
# Adapted from robotraconteur_training_sim camera_client_captureframe.py.
# capture_frame() returns a standard Image structure: image_info (width,
# height, encoding, ...) and the pixel data. ImageUtil (RobotRaconteurCompanion)
# converts it to a numpy array in OpenCV order: rows, columns, BGR.
#
# The camera hangs above the table looking down. Its images are rendered by the
# 3D view in the panel, so keep the panel open.

from RobotRaconteur.Client import *
from RobotRaconteurCompanion.Util.ImageUtil import ImageUtil
from IPython.display import display, Image as ShowImage
from PIL import Image
import numpy as np
import io

cam = RRN.ConnectService('rr+tcp://localhost:59823?service=camera')
print("Camera:", cam.device_info.user_description)

# Intrinsic matrix K (pixels) and the camera pose from camera_info
calib = cam.camera_info.calibration
print("K =\n", np.round(calib.K, 1))

image_util = ImageUtil(client_obj=cam)
frame = cam.capture_frame()
info = frame.image_info
print(f"Image: {info.width} x {info.height}, encoding {info.encoding}, {len(frame.data)} bytes")

bgr = image_util.image_to_array(frame)
rgb = bgr[:, :, ::-1]
print("Array shape:", bgr.shape, bgr.dtype)

# Find the red block: pixels much redder than green and blue
r, g, b = (rgb[:, :, i].astype(int) for i in range(3))
mask = (r > 150) & (r - g > 70) & (r - b > 70)
rows, cols = np.nonzero(mask)
print(f"Red pixels: {mask.sum()}, centered at column {cols.mean():.0f}, row {rows.mean():.0f}")

# Show the image with the red pixels marked (display() shows images in the output)
marked = rgb.copy()
marked[mask] = [255, 255, 0]
buf = io.BytesIO()
Image.fromarray(np.ascontiguousarray(marked)).save(buf, "JPEG", quality=85)
display(ShowImage(data=buf.getvalue(), format="jpeg"))

# capture_frame_compressed() returns the JPEG file instead: much less data
jpeg = cam.capture_frame_compressed()
print("Compressed:", len(jpeg.data), "bytes")
display(ShowImage(data=jpeg.data.tobytes(), format="jpeg", width=320))
