#lang racket/base
;; Vacuum gripper (com.robotraconteur.robotics.tool.Tool)
;; ======================================================
;;
;; Note: starting Racket takes 10 to 60 seconds in this demo. The wait is caused by the
;; browser setup (a whole Linux virtual machine with an emulated CPU), not by
;; Racket or Robot Raconteur: on a normal computer this program starts in about a second.
;;
;; The gripper is a separate Robot Raconteur service: a standard "Tool".
;; close() turns the suction on and open() turns it off. The suction cup picks
;; a block when it touches the block's top face.
;;
;; The joint angles below put the suction cup above, on and next to the green
;; block. They were computed with inverse kinematics (the Python version of this
;; example shows how, with general_robotics_toolbox).

(require robotraconteur racket/math racket/string)

(define (deg->rad d) (* d (/ pi 180.0)))

(define robot (rr-connect "rr+tcp://localhost:52511?service=robot"))
(define gripper (rr-connect "rr+tcp://localhost:52521?service=gripper"))

(define tool-flags (rr-enum-values gripper "com.robotraconteur.robotics.tool.ToolStateFlags"))
(define modes (rr-enum-values robot "com.robotraconteur.robotics.robot.RobotCommandMode"))
(define halt (cdr (assoc "halt" modes)))

(printf "Gripper: ~a\n" (rr-struct-ref (rr-get gripper "device_info") "user_description"))
;; tcp is the tool center point (the cup face) relative to the flange: a
;; com.robotraconteur.geometry.Transform with a rotation and a translation
(define tcp (rr-struct-ref (rr-struct-ref (rr-get gripper "tool_info") "tcp") "translation"))
(printf "TCP offset from the flange (m): ~a ~a ~a\n"
        (rr-struct-ref tcp "x") (rr-struct-ref tcp "y") (rr-struct-ref tcp "z"))

(define (move q-deg [speed 1.0])
  (rr-call robot "jog_freespace" (for/vector ([d q-deg]) (deg->rad d)) (make-vector 6 speed) #t))

(define (gripper-state)
  (sleep 0.3)  ; the tool_state wire updates 10 times per second: wait for a fresh value
  (define-values (state ts) (rr-wire-peek-in gripper "tool_state"))
  (define f (rr-struct-ref state "tool_state_flags"))
  (string-join (for/list ([n '("opened" "closed" "gripping" "missed")]
                          #:unless (zero? (bitwise-and f (cdr (assoc n tool-flags)))))
                 n)
               ", "))

(rr-set! robot "command_mode" halt)
(rr-set! robot "command_mode" (cdr (assoc "jog" modes)))

;; The green block: 5 cm cube on the table at x=0.62, y=0.12 (robot base frame)
(move '(-1.23 -66.38 94.07 -117.70 -90 -91.23))         ; 10 cm above the block
(move '(-1.23 -58.73 99.51 -130.78 -90 -91.23) 0.5)     ; touch the top face
(rr-call gripper "close")                               ; suction on
(printf "Gripper: ~a\n" (gripper-state))

(move '(-1.23 -69.15 90.08 -110.93 -90 -91.23))         ; lift
(move '(-23.46 -92.93 118.18 -115.26 -90 -113.46))      ; carry
(move '(-23.46 -77.72 129.51 -141.79 -90 -113.46) 0.5)
(rr-call gripper "open")                                ; suction off: the block drops
(printf "Gripper: ~a\n" (gripper-state))
(move '(-23.46 -92.93 118.18 -115.26 -90 -113.46))

(rr-set! robot "command_mode" halt)
(rr-close robot)
(rr-close gripper)
(displayln "Done. Use 'Reset scene' in the panel to put the blocks back.")
