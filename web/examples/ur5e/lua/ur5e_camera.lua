-- Camera (com.robotraconteur.imaging.Camera)
-- ==========================================
--
-- capture_frame() returns a standard Image structure: image_info (width,
-- height, encoding, ...) and the pixel data.
--
-- The camera hangs above the table looking down. Its images are rendered by the
-- 3D view in the panel, so keep the panel open.

local rr = require("robotraconteur")

local cam = rr.connectService("rr+tcp://localhost:59823?service=camera")
print("Camera: " .. cam:getProperty("device_info").user_description)

-- Intrinsic matrix K (pixels) from camera_info, a 3 x 3 array stored column by column
local K = cam:getProperty("camera_info").calibration.K
print(string.format("K = [%.1f %.1f %.1f; %.1f %.1f %.1f; %.1f %.1f %.1f]",
    K[1], K[4], K[7], K[2], K[5], K[8], K[3], K[6], K[9]))

local frame = cam:callFunction("capture_frame")
local info = frame.image_info
local encodings = cam:getConstants("com.robotraconteur.image").ImageEncoding
print(string.format("Image: %d x %d, encoding %d (rgb888 = %d), %d bytes", info.width, info.height,
    info.encoding, encodings.rgb888, frame.data:numel()))

-- The data is one byte per color, row after row. Find the red block: pixels
-- much redder than green and blue.
local data, w = frame.data, info.width
local count, sum_col, sum_row = 0, 0, 0
for row = 0, info.height - 1 do
    for col = 0, w - 1 do
        local i = (row * w + col) * 3 + 1
        local r, g, b = data[i], data[i + 1], data[i + 2]
        if r > 150 and r - g > 70 and r - b > 70 then
            count = count + 1
            sum_col = sum_col + col
            sum_row = sum_row + row
        end
    end
end
print(string.format("Red pixels: %d, centered at column %.0f, row %.0f", count, sum_col / count, sum_row / count))

-- capture_frame_compressed() returns the JPEG file instead: much less data
local jpeg = cam:callFunction("capture_frame_compressed")
print("Compressed: " .. jpeg.data:numel() .. " bytes")
cam:close()
