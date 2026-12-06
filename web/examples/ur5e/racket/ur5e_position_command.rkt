#lang racket/base
;; Stream joint commands (position_command wire)
;; =============================================
;;
;; Note: starting Racket takes 10 to 60 seconds in this demo. The wait is caused by the
;; browser setup (a whole Linux virtual machine with an emulated CPU), not by
;; Racket or Robot Raconteur: on a normal computer this program starts in about a second.
;;
;; In "position_command" mode the client streams a joint command for every
;; update, like a real-time controller. Each command carries:
;;   seqno        increasing command counter
;;   state_seqno  seqno of the latest robot_state: the driver ignores stale
;;                commands (a safety check if the client falls behind)
;;
;; The emulated computer is slow, so this loop runs at about 10 Hz instead of
;; the usual 100 Hz or more.

(require robotraconteur racket/format racket/math racket/string)

(define (now) (/ (current-inexact-milliseconds) 1000.0))
(define (degrees3 q)
  (string-join (for/list ([v q] [i 3]) (~r (* v (/ 180.0 pi)) #:precision 0)) " "))

(define c (rr-connect "rr+tcp://localhost:52511?service=robot"))
(define modes (rr-enum-values c "com.robotraconteur.robotics.robot.RobotCommandMode"))
(define halt (cdr (assoc "halt" modes)))

(rr-set! c "command_mode" halt)
(rr-set! c "command_mode" (cdr (assoc "position_command" modes)))

;; Connect the wires: commands out, state in
(define cmd-w (rr-wire-connect c "position_command"))
(define state-w (rr-wire-connect c "robot_state"))
(define q0 (rr-struct-ref (rr-wire-wait-in-value state-w) "joint_position"))

(define t0 (now))
(let loop ([seqno 2])
  (define t (- (now) t0))
  (when (< t 8)
    (define state (rr-wire-in-value state-w))
    (define cmd (rr-new-structure c "com.robotraconteur.robotics.robot.RobotJointCommand"))
    (rr-struct-set! cmd "seqno" seqno)
    (rr-struct-set! cmd "state_seqno" (rr-struct-ref state "seqno"))
    ;; Circle-ish motion with the shoulder and elbow
    (define offset (vector (* 0.3 (sin t)) (* 0.2 (sin t)) (- (* 0.2 (cos t)) 0.2) 0.0 0.0 0.0))
    (define q (for/vector ([a q0] [d offset]) (+ a d)))
    (rr-struct-set! cmd "command" q)
    (rr-wire-set-out-value! cmd-w cmd)
    (when (zero? (modulo seqno 10))
      (printf "t=~a s  commanded [~a]  actual [~a]\n" (~a (~r t #:precision '(= 1)) #:min-width 4 #:align 'right)
              (degrees3 q) (degrees3 (rr-struct-ref state "joint_position"))))
    (sleep 0.1)
    (loop (add1 seqno))))

(rr-wire-close cmd-w)
(rr-wire-close state-w)
(rr-set! c "command_mode" halt)
(rr-close c)
(displayln "Done")
