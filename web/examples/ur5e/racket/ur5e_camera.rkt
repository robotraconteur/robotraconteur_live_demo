#lang racket/base
;; Camera (com.robotraconteur.imaging.Camera)
;; ==========================================
;;
;; Note: starting Racket takes 10 to 60 seconds in this demo. The wait is caused by the
;; browser setup (a whole Linux virtual machine with an emulated CPU), not by
;; Racket or Robot Raconteur: on a normal computer this program starts in about a second.
;;
;; capture_frame() returns a standard Image structure: image_info (width,
;; height, encoding, ...) and the pixel data.
;;
;; The camera hangs above the table looking down. Its images are rendered by the
;; 3D view in the panel, so keep the panel open.

(require robotraconteur racket/format)

(define cam (rr-connect "rr+tcp://localhost:59823?service=camera"))
(printf "Camera: ~a\n" (rr-struct-ref (rr-get cam "device_info") "user_description"))

;; Intrinsic matrix K (pixels) from camera_info: an rr-multidim (dims and a
;; vector of the numbers, stored column by column)
(define K (rr-struct-ref (rr-struct-ref (rr-get cam "camera_info") "calibration") "K"))
(displayln "K =")
(for ([row 3])
  (displayln (apply string-append
                    (for/list ([col 3])
                      (~a (~r (vector-ref (rr-multidim-array K) (+ (* col 3) row)) #:precision '(= 1)) #:min-width 8 #:align 'right)))))

(define frame (rr-call cam "capture_frame"))
(define info (rr-struct-ref frame "image_info"))
(define width (rr-struct-ref info "width"))
(define height (rr-struct-ref info "height"))
(define rgb888 (cdr (assoc "rgb888" (rr-enum-values cam "com.robotraconteur.image.ImageEncoding"))))
(define data (rr-struct-ref frame "data"))   ; a vector of bytes (0 to 255)
(printf "Image: ~a x ~a, encoding ~a (rgb888 = ~a), ~a bytes\n" width height
        (rr-struct-ref info "encoding") rgb888 (vector-length data))

;; The data is one byte per color, row after row. Find the red block: pixels
;; much redder than green and blue.
(define-values (count sum-col sum-row)
  (for*/fold ([count 0] [sum-col 0] [sum-row 0])
             ([row height] [col width])
    (define i (* 3 (+ (* row width) col)))
    (define-values (r g b) (values (vector-ref data i) (vector-ref data (+ i 1)) (vector-ref data (+ i 2))))
    (if (and (> r 150) (> (- r g) 70) (> (- r b) 70))
        (values (add1 count) (+ sum-col col) (+ sum-row row))
        (values count sum-col sum-row))))
(printf "Red pixels: ~a, centered at column ~a, row ~a\n" count
        (~r (/ sum-col count 1.0) #:precision 0) (~r (/ sum-row count 1.0) #:precision 0))

;; capture_frame_compressed() returns the JPEG file instead: much less data
(define jpeg (rr-call cam "capture_frame_compressed"))
(printf "Compressed: ~a bytes\n" (vector-length (rr-struct-ref jpeg "data")))
(rr-close cam)
