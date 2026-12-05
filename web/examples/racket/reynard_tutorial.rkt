#lang racket/base
;; Reynard the Robot with Robot Raconteur in Racket
;; ================================================
;;
;; Note: starting Racket takes 10 to 60 seconds in this demo. The wait is caused by the
;; browser setup (a whole Linux virtual machine with an emulated CPU), not by
;; Racket or Robot Raconteur: on a normal computer this program starts in about a second.
;;
;; This Racket program runs inside a small Linux virtual machine in your browser.
;; Nothing is installed on your computer and no server runs your code.
;; Click "Run" (or press Ctrl+Enter) to run the whole file. Edit it and run it again!
;;
;; This demo uses software emulation and is not reflective of real world
;; Robot Raconteur performance.
;;
;; The Reynard the Robot simulation and its Robot Raconteur service also run
;; inside the virtual machine. The panel on the right shows the robot.

(require robotraconteur racket/format racket/math racket/sequence)

(define (deg->rad d) (* d (/ pi 180.0)))
(define (rad->deg r) (* r (/ 180.0 pi)))
(define (fmt x) (~r x #:precision '(= 3)))

;; Connect to Reynard. Robot Raconteur uses URLs to find services.
;; Calls block until the service answers.
(define c (rr-connect "rr+tcp://localhost:29200?service=reynard"))

;; Say something. Look for the message in the Reynard panel.
(rr-call c "say" "Hello from Racket in the browser!")

;; Move the robot. Positions are in meters.
(rr-call c "teleport" 0.1 -0.2)
(sleep 0.5)
(define pos (rr-get c "robot_position"))
(printf "Robot position: (~a, ~a)\n" (fmt (sequence-ref pos 0)) (fmt (sequence-ref pos 1)))

;; Move the arm. Joint angles are in radians.
(rr-call c "setf_arm_position" (deg->rad 100) (deg->rad -30) (deg->rad -70))
(sleep 0.5)
(define arm (rr-call c "getf_arm_position"))
(printf "Arm angles (degrees): ~a\n"
        (for/list ([a arm]) (~r (rad->deg a) #:precision '(= 1))))

;; Read the latest robot state streamed over a "wire".
(define-values (state ts) (rr-wire-peek-in c "state"))
(printf "State: position ~a\n" (for/list ([v (rr-struct-ref state "robot_position")]) (fmt v)))

;; Drive the robot with a velocity command and watch the state change.
;; drive_robot(vel_x, vel_y, timeout, wait): with wait #f it returns immediately.
(rr-call c "drive_robot" 0.05 0.0 2.0 #f)
(for ([i 5])
  (define-values (s _) (rr-wire-peek-in c "state"))
  (printf "t=~a x=~a\n" (~r (rr-struct-ref s "time") #:precision '(= 2))
          (fmt (sequence-ref (rr-struct-ref s "robot_position") 0)))
  (sleep 0.5))

;; Change Reynard's color (red, green, blue between 0 and 1).
(rr-set! c "color" (vector 0.2 0.5 0.9))

(rr-close c)
(displayln "Done! Try the other examples in the file menu at the top.")
