#lang racket/base
;; UR5e robot with the Robot Raconteur standard types, in Racket
;; =============================================================
;;
;; Note: starting Racket takes 10 to 60 seconds in this demo. The wait is caused by the
;; browser setup (a whole Linux virtual machine with an emulated CPU), not by
;; Racket or Robot Raconteur: on a normal computer this program starts in about a second.
;;
;; This Racket program runs inside a small Linux virtual machine in your browser.
;; Click "Run" (or press Ctrl+Enter) to run the whole file. Edit it and run it again!
;;
;; A simulated UR5e robot, a vacuum gripper and an overhead camera run in the same
;; virtual machine. Their drivers use the Robot Raconteur *standard types*
;; (com.robotraconteur.robotics.robot.Robot, ...), so this program would work
;; the same way with a real robot that has a Robot Raconteur driver: only the URL
;; changes. The panel on the right shows the robot.
;;
;; This demo uses software emulation and is not reflective of real world
;; Robot Raconteur performance.

(require robotraconteur racket/format racket/math racket/string)

(define (deg->rad d) (* d (/ pi 180.0)))
(define (rad->deg r) (* r (/ 180.0 pi)))
(define (fmt x [digits 3]) (~r x #:precision (list '= digits)))
(define (degrees q) (format "[~a]" (string-join (for/list ([v q]) (~r (rad->deg v) #:precision 0)) " ")))

;; Connect to the robot driver
(define c (rr-connect "rr+tcp://localhost:52511?service=robot"))

;; robot_info describes the robot: device information, joints and kinematics.
;; Structures are read with rr-struct-ref.
(define info (rr-get c "robot_info"))
(define device-info (rr-struct-ref info "device_info"))
(printf "Robot: ~a - ~a\n" (rr-struct-ref (rr-struct-ref device-info "model") "name")
        (rr-struct-ref device-info "user_description"))
(for ([j (rr-struct-ref info "joint_info")])
  (define lim (rr-struct-ref j "joint_limits"))
  (printf "  ~a ~a to ~a deg, max ~a rad/s\n"
          (~a (rr-struct-ref (rr-struct-ref j "joint_identifier") "name") #:min-width 20)
          (~a (fmt (rad->deg (rr-struct-ref lim "lower")) 1) #:min-width 7 #:align 'right)
          (~a (fmt (rad->deg (rr-struct-ref lim "upper")) 1) #:min-width 6 #:align 'right)
          (fmt (rr-struct-ref lim "velocity") 2)))

;; Enum values such as RobotCommandMode come from the service definition
(define (enum type name)
  (cdr (assoc name (rr-enum-values c (string-append "com.robotraconteur.robotics.robot." type)))))
(define halt (enum "RobotCommandMode" "halt"))
(define jog (enum "RobotCommandMode" "jog"))

;; robot_state is a "wire": the driver streams the latest state.
;; rr-wire-peek-in returns two values: the state and its timestamp.
(define-values (state ts) (rr-wire-peek-in c "robot_state"))
(printf "Command mode: ~a (halt = ~a)\n" (rr-struct-ref state "command_mode") halt)
(printf "Joint angles (deg): ~a\n" (degrees (rr-struct-ref state "joint_position")))
(printf "Enabled: ~a\n"
        (not (zero? (bitwise-and (rr-struct-ref state "robot_state_flags") (enum "RobotStateFlags" "enabled")))))

;; To move, select a command mode. Always switch to "halt" first.
(rr-set! c "command_mode" halt)
(rr-set! c "command_mode" jog)

;; jog_freespace moves to joint angles (radians) with a maximum joint speed.
;; The last argument (wait = #t) returns when the move is finished.
(define (jog-to . q-deg)
  (rr-call c "jog_freespace" (list->vector (map deg->rad q-deg)) (make-vector 6 1.0) #t))
(jog-to 30 -75 70 -90 -90 0)
(jog-to -30 -90 90 -60 -90 90)
(jog-to 0 -90 90 -90 -90 0)   ; home

;; The state also has the pose of the robot flange (tool0) relative to the
;; robot base: one com.robotraconteur.geometry.Pose per kinematic chain, with
;; a position (x, y, z in meters) and an orientation quaternion (w, x, y, z).
(define-values (state2 ts2) (rr-wire-peek-in c "robot_state"))
(define pose (vector-ref (rr-struct-ref state2 "kin_chain_tcp") 0))
(define p (rr-struct-ref pose "position"))
(define q (rr-struct-ref pose "orientation"))
(printf "Flange position (m): x=~a y=~a z=~a\n"
        (fmt (rr-struct-ref p "x")) (fmt (rr-struct-ref p "y")) (fmt (rr-struct-ref p "z")))
(printf "Flange orientation: w=~a x=~a y=~a z=~a\n" (fmt (rr-struct-ref q "w"))
        (fmt (rr-struct-ref q "x")) (fmt (rr-struct-ref q "y")) (fmt (rr-struct-ref q "z")))

;; Back to halt
(rr-set! c "command_mode" halt)
(rr-close c)
(displayln "Done! Try the other examples in the file menu at the top.")
