#!/bin/sh
# Install the Robot Raconteur clients of the other example languages from the build outputs in $1 (build/):
#   octave/octave.tar.gz        small Octave (scripts/build_octave.sh)              -> /opt/octave, octave-cli on PATH
#   lang_modules/octave/        RobotRaconteurOct.oct + .m API                      -> /usr/share/octave/robotraconteur
#   lang_modules/lua/           robotraconteur.so for Lua 5.4                        -> /usr/lib/lua/5.4
#   lang_modules/node/          npm packages robotraconteur, robotraconteur-node    -> /opt/rrsandbox/node/node_modules
#                                                                                     (linked from /root/node_modules)
#   lang_modules/racket/        the robotraconteur Racket collection                -> /opt/rrsandbox/racket (compiled)
# Each part is skipped if its build output (or its interpreter) is missing. Used by image/Containerfile and by
# scripts/run_lang_native_test.sh.
set -e
B=${1:-/build}

if [ -f "$B/octave/octave.tar.gz" ] && [ -d "$B/lang_modules/octave" ]; then
    tar xzf "$B/octave/octave.tar.gz" -C /
    ln -sf /opt/octave/bin/octave-cli /usr/local/bin/octave-cli
    rm -rf /usr/share/octave/robotraconteur && mkdir -p /usr/share/octave
    cp -r "$B/lang_modules/octave" /usr/share/octave/robotraconteur
    octave-cli --no-gui --quiet --norc --eval \
        "addpath('/usr/share/octave/robotraconteur'); RobotRaconteur.GetRegisteredServiceTypes(); disp('octave ok')"
fi

if [ -f "$B/lang_modules/lua/robotraconteur.so" ] && command -v lua5.4 >/dev/null; then
    mkdir -p /usr/lib/lua/5.4
    cp "$B/lang_modules/lua/robotraconteur.so" /usr/lib/lua/5.4/
    lua5.4 -e 'require("robotraconteur"); print("lua ok")'
fi

if [ -d "$B/lang_modules/node/node_modules" ] && command -v node >/dev/null; then
    rm -rf /opt/rrsandbox/node && mkdir -p /opt/rrsandbox/node
    cp -r "$B/lang_modules/node/node_modules" /opt/rrsandbox/node/
    # The client gives up after 15 s: the TCP transport closes a connection without a message from the server, and
    # a request fails without a reply. The emulated machine can stall longer than that on a slow host, so allow
    # 2 minutes and 1 minute (the heartbeat still runs every 5 s)
    TCPJS=/opt/rrsandbox/node/node_modules/robotraconteur-node/dist/transports/TcpTransport.js
    NODEJS=/opt/rrsandbox/node/node_modules/robotraconteur/dist/Node.js
    sed -i 's/defaultReceiveTimeout = 15000;/defaultReceiveTimeout = 120000;/' "$TCPJS"
    sed -i 's/this.requestTimeout = 15000;/this.requestTimeout = 60000;/' "$NODEJS"
    grep -q 'defaultReceiveTimeout = 120000;' "$TCPJS" && grep -q 'this.requestTimeout = 60000;' "$NODEJS" || {
        echo "TypeScript client timeouts not patched" >&2; exit 1; }
    # The pre-started Node.js process of guest/rr_lang_runner.py (resolves the packages from its own folder)
    cp "$(dirname "$0")/node_prestart.mjs" /opt/rrsandbox/node/
    # ES module imports ignore NODE_PATH; they look in node_modules of the program's folder and its parents, so
    # this serves programs anywhere under /root (the work folder is /root/work)
    ln -sfn /opt/rrsandbox/node/node_modules /root/node_modules
    mkdir -p /root/work
    printf 'import "robotraconteur"; import "robotraconteur-node"; console.log("typescript ok");\n' > /root/work/.check.mts
    node /root/work/.check.mts && rm /root/work/.check.mts
fi

if [ -d "$B/lang_modules/racket/robotraconteur" ] && command -v raco >/dev/null; then
    rm -rf /opt/rrsandbox/racket && mkdir -p /opt/rrsandbox/racket
    cp -r "$B/lang_modules/racket/robotraconteur" /opt/rrsandbox/racket/
    rm -rf /opt/rrsandbox/racket/robotraconteur/scribblings
    raco link --installation -n robotraconteur /opt/rrsandbox/racket/robotraconteur
    raco setup --no-docs --no-user -l robotraconteur
    racket -l racket/base -l robotraconteur -e '(displayln "racket ok")'
fi
