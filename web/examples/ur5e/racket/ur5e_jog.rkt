#lang racket/base
;; Jog the UR5e (jog_freespace and jog_joint)
;; ==========================================
;;
;; Note: starting Racket takes 10 to 60 seconds in this demo. The wait is caused by the
;; browser setup (a whole Linux virtual machine with an emulated CPU), not by
;; Racket or Robot Raconteur: on a normal computer this program starts in about a second.
;;
;; "jog" mode is for interactive motion: each call starts a new move, and a new
;; call replaces the previous one. The jog buttons in the panel use jog_joint.

(require robotraconteur racket/format racket/math racket/vector)

(define (rad->deg r) (* r (/ 180.0 pi)))
(define (now) (/ (current-inexact-milliseconds) 1000.0))

(define c (rr-connect "rr+tcp://localhost:52511?service=robot"))
(define modes (rr-enum-values c "com.robotraconteur.robotics.robot.RobotCommandMode"))
(define halt (cdr (assoc "halt" modes)))
(define jog (cdr (assoc "jog" modes)))

(rr-set! c "command_mode" halt)
(rr-set! c "command_mode" jog)

(define (joint-position)
  (define-values (state ts) (rr-wire-peek-in c "robot_state"))
  (rr-struct-ref state "joint_position"))
(define start (joint-position))
(define max-vel (make-vector 6 1.0))

;; Follow a sine wave on the base joint for 8 seconds, without waiting for each move
(define t0 (now))
(let loop ()
  (define t (- (now) t0))
  (when (< t 8)
    (define target (vector-copy start))
    (vector-set! target 0 (+ (vector-ref start 0) (* 0.4 (sin (/ (* 2 pi t) 4)))))
    (rr-call c "jog_freespace" target max-vel #f)
    (printf "t=~a s  base joint ~a deg\n" (~a (~r t #:precision '(= 1)) #:min-width 4 #:align 'right)
            (~a (~r (rad->deg (vector-ref (joint-position) 0)) #:precision '(= 1)) #:min-width 6 #:align 'right))
    (sleep 0.25)
    (loop)))

;; jog_joint drives joints at a velocity (rad/s) for a time (s)
(rr-call c "jog_joint" (vector 0.0 0.0 0.0 0.0 0.0 0.8) 1.5 #t)
(rr-call c "jog_joint" (vector 0.0 0.0 0.0 0.0 0.0 -0.8) 1.5 #t)

;; Return to the start
(rr-call c "jog_freespace" start max-vel #t)
(rr-set! c "command_mode" halt)
(rr-close c)
(displayln "Done")
