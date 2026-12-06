#lang racket/base
;; Joint trajectories (execute_trajectory)
;; =======================================
;;
;; Note: starting Racket takes 10 to 60 seconds in this demo. The wait is caused by the
;; browser setup (a whole Linux virtual machine with an emulated CPU), not by
;; Racket or Robot Raconteur: on a normal computer this program starts in about a second.
;;
;; In "trajectory" mode the driver follows a JointTrajectory: a list of
;; waypoints with joint positions and times. execute_trajectory returns a
;; *generator*: call rr-generator-next to follow the progress until the motion
;; is done (it returns eof). Trajectories sent while one is running are queued.

(require robotraconteur racket/format racket/math racket/list)

(define (deg->rad d) (* d (/ pi 180.0)))
(define (now) (/ (current-inexact-milliseconds) 1000.0))

(define c (rr-connect "rr+tcp://localhost:52511?service=robot"))
(define joint-names
  (for/list ([j (rr-struct-ref (rr-get c "robot_info") "joint_info")])
    (rr-struct-ref (rr-struct-ref j "joint_identifier") "name")))
(define modes (rr-enum-values c "com.robotraconteur.robotics.robot.RobotCommandMode"))
(define halt (cdr (assoc "halt" modes)))

(rr-set! c "command_mode" halt)
(rr-set! c "command_mode" (cdr (assoc "trajectory" modes)))

;; Waypoints every 50 ms between the given points (waypoints must be under 100 ms apart).
;; rr-new-structure makes a structure with every field at its default value.
(define (waypoint q t)
  (define wp (rr-new-structure c "com.robotraconteur.robotics.trajectory.JointTrajectoryWaypoint"))
  (rr-struct-set! wp "joint_position" q)
  (rr-struct-set! wp "time_from_start" t)
  wp)

(define (make-trajectory joint-positions times)
  (define waypoints
    (append
     (for*/list ([i (in-range (sub1 (length times)))]
                 [n (in-value (max 1 (exact-ceiling (/ (- (list-ref times (add1 i)) (list-ref times i)) 0.05))))]
                 [k (in-range n)])
       (define s (/ k n 1.0))
       (define-values (qa qb) (values (list-ref joint-positions i) (list-ref joint-positions (add1 i))))
       (define-values (ta tb) (values (list-ref times i) (list-ref times (add1 i))))
       (waypoint (for/vector ([a qa] [b qb]) (+ (* (- 1 s) a) (* s b)))
                 (+ ta (* s (- tb ta)))))
     (list (waypoint (last joint-positions) (exact->inexact (last times))))))
  (define traj (rr-new-structure c "com.robotraconteur.robotics.trajectory.JointTrajectory"))
  (rr-struct-set! traj "joint_names" joint-names)
  (rr-struct-set! traj "waypoints" waypoints)
  traj)

(define-values (state ts) (rr-wire-peek-in c "robot_state"))
(define q-start (rr-struct-ref state "joint_position"))
(define q-a (for/vector ([d '(40 -70 100 -120 -90 0)]) (deg->rad d)))
(define q-b (for/vector ([d '(-40 -110 120 -100 -90 45)]) (deg->rad d)))

(define traj (make-trajectory (list q-start q-a q-b q-start) '(0 2 4 6)))
(define count (length (rr-struct-ref traj "waypoints")))
(printf "Trajectory with ~a waypoints\n" count)

(rr-set! c "speed_ratio" 1.0)
(define gen (rr-call c "execute_trajectory" traj))
(define t0 (now))
(let loop ()
  (define status (rr-generator-next gen))
  (unless (eof-object? status)   ; eof: the trajectory is done
    (printf "~a s: trajectory time ~a s, waypoint ~a of ~a\n" (~a (~r (- (now) t0) #:precision '(= 1)) #:min-width 4 #:align 'right)
            (~r (rr-struct-ref status "trajectory_time") #:precision '(= 2))
            (rr-struct-ref status "current_waypoint") count)
    (loop)))

;; speed_ratio scales the speed: 0.5 is half speed
(rr-set! c "speed_ratio" 2.0)
(displayln "Again at double speed")
(define t1 (now))
(void (rr-generator->list (rr-call c "execute_trajectory" traj)))   ; runs it to the end
(printf "Done in ~a s\n" (~r (- (now) t1) #:precision '(= 1)))
(rr-set! c "speed_ratio" 1.0)
(rr-set! c "command_mode" halt)
(rr-close c)
