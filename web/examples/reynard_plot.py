# Plot Reynard's path
# ===================
#
# Drive Reynard, record its position, and plot the path with Plotly.
# Python only builds a description of the figure; your browser draws it,
# so plotting is fast even in the emulated computer. Hover, zoom and pan work.

from RobotRaconteur.Client import *
import time
import plotly.graph_objects as go

c = RRN.ConnectService('rr+tcp://localhost:29200?service=reynard')

# Start on the left and drive diagonally down for 2 seconds
c.teleport(-0.5, 0)
c.drive_robot(0.1, -0.05, 2.0, False)

xs, ys = [], []
t0 = time.time()
while time.time() - t0 < 2.5:
    state, _ = c.state.PeekInValue()
    xs.append(state.robot_position[0])
    ys.append(state.robot_position[1])
    time.sleep(0.1)
print(f"Recorded {len(xs)} samples")

fig = go.Figure(go.Scatter(x=xs, y=ys, mode="lines+markers"))
fig.update_layout(title="Reynard path", xaxis_title="x (m)", yaxis_title="y (m)", width=600, height=400)
fig.show()
