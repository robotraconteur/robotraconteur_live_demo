#lang racket/base
;; Robot Raconteur events and callbacks in Racket
;; ==============================================
;;
;; Note: starting Racket takes 10 to 60 seconds in this demo. The wait is caused by the
;; browser setup (a whole Linux virtual machine with an emulated CPU), not by
;; Racket or Robot Raconteur: on a normal computer this program starts in about a second.
;;
;; Robot Raconteur services can send events to clients. Reynard sends the
;; "new_message" event when someone types in the Talk box of the Reynard panel.
;;
;; Click "Run", then type a message in the Talk box on the right.
;; Listeners run on the connection's own Racket thread while the main program
;; keeps running. Click "Stop" when you are done.

(require robotraconteur)

(define c (rr-connect "rr+tcp://localhost:29200?service=reynard"))

(rr-add-event-listener! c "new_message"
  (lambda (msg)
    (printf "Reynard received: ~a\n" msg)
    ;; Answer back. Calling the service from a listener is fine.
    (rr-call c "say" (format "You said: ~a" msg))))

(displayln "Type a message in Reynard's Talk box. Click Stop to end.")
(rr-call c "say" "Talk to me!")

;; Keep the program running so events can arrive
(let loop ()
  (sleep 0.5)
  (loop))
