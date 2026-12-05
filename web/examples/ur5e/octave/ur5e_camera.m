% Camera (com.robotraconteur.imaging.Camera)
% ==========================================
%
% Note: starting Octave takes 10 to 60 seconds in this demo. The wait is caused by the
% browser setup (a whole Linux virtual machine with an emulated CPU), not by
% Octave or Robot Raconteur: on a normal computer this program starts in about a second.
%
% capture_frame() returns a standard Image structure: image_info (width,
% height, encoding, ...) and the pixel data.
%
% The camera hangs above the table looking down. Its images are rendered by the
% 3D view in the panel, so keep the panel open.

cam = RobotRaconteur.ConnectService('rr+tcp://localhost:59823?service=camera');
device_info = cam.device_info;
printf('Camera: %s\n', device_info.user_description);

% Intrinsic matrix K (pixels) from camera_info
camera_info = cam.camera_info;
disp('K =');
disp(round(camera_info.calibration.K * 10) / 10);

frame = cam.capture_frame();
info = frame.image_info;
image_const = RobotRaconteur.GetConstants(cam, 'com.robotraconteur.image');
printf('Image: %d x %d, encoding %d (rgb888 = %d), %d bytes\n', info.width, info.height, ...
       info.encoding, image_const.ImageEncoding.rgb888, numel(frame.data));

% The data is one byte per color, row after row: reshape it to height x width x 3
img = permute(reshape(frame.data, 3, info.width, info.height), [3, 2, 1]);
printf('Array size: %s\n', mat2str(size(img)));

% Find the red block: pixels much redder than green and blue
r = double(img(:, :, 1)); g = double(img(:, :, 2)); b = double(img(:, :, 3));
mask = (r > 150) & (r - g > 70) & (r - b > 70);
[rows, cols] = find(mask);
printf('Red pixels: %d, centered at column %.0f, row %.0f\n', nnz(mask), mean(cols), mean(rows));

% capture_frame_compressed() returns the JPEG file instead: much less data
jpeg = cam.capture_frame_compressed();
printf('Compressed: %d bytes\n', numel(jpeg.data));
RobotRaconteur.DisconnectService(cam);
