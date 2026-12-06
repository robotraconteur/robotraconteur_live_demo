#lang racket/base
;; Interactive Reynard in Racket
;; =============================
;;
;; Note: starting Racket takes 10 to 60 seconds in this demo. The wait is caused by the
;; browser setup (a whole Linux virtual machine with an emulated CPU), not by
;; Racket or Robot Raconteur: on a normal computer this program starts in about a second.
;;
;; read-line reads a line from the Input box below the output.
;; Type a command and press Enter. An empty line ends the program.
;;
;; Commands:
;;   say <text>         Reynard says the text
;;   go <x> <y>         move Reynard to x, y (meters, about -1 to 1)
;;   color <r> <g> <b>  change the color (0 to 1)

(require robotraconteur racket/string)

(define c (rr-connect "rr+tcp://localhost:29200?service=reynard"))

(define (numbers text)
  (for/vector ([v (string-split text)])
    (define n (string->number v))
    (unless (real? n) (error (format "not a number: ~a" v)))
    (exact->inexact n)))

(let loop ()
  (display "Command: ")
  (flush-output)
  (define line (read-line))
  (unless (or (eof-object? line) (string=? (string-trim line) ""))
    (define parts (string-split (string-trim line) " " #:trim? #t #:repeat? #t))
    (define cmd (car parts))
    (define args (string-join (cdr parts) " "))
    (with-handlers ([exn:fail? (lambda (e) (printf "Error: ~a\n" (exn-message e)))])
      (cond
        [(string=? cmd "say") (rr-call c "say" args) (displayln "OK")]
        [(string=? cmd "go")
         (define xy (numbers args))
         (rr-call c "teleport" (vector-ref xy 0) (vector-ref xy 1))
         (displayln "OK")]
        [(string=? cmd "color") (rr-set! c "color" (numbers args)) (displayln "OK")]
        [else (printf "Unknown command: ~a\n" cmd)]))
    (loop)))

(rr-close c)
(displayln "Bye!")
