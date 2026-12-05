# Hand-laid-out UML use-case diagram (SVG)
GREEN, DARK, SOFT, UCF, GREY = "#2f6b4f", "#1f3a2e", "#e7f1ea", "#f4f8f5", "#555"
W = 1400
UC = [  # (id, label, actors)
 ("browse", "Browse and filter projects", ["guest"]),
 ("search", "Search projects, ideas, organizations", ["guest"]),
 ("lang", "Switch language (EN / RU / KZ) and theme", ["guest"]),
 ("register", "Register", ["guest"]),
 ("verify", "Verify email", ["email"]),
 ("reset", "Reset password", ["user", "email"]),
 ("login", "Log in", ["user"]),
 ("profile", "Edit profile and photo", ["user"]),
 ("propose", "Propose an idea", ["user"]),
 ("vote", "Vote for ideas", ["user"]),
 ("apply", "Apply to a project", ["volunteer"]),
 ("myapps", "Track my applications", ["volunteer"]),
 ("cert", "Download certificate (PDF)", ["volunteer"]),
 ("myideas", "View “My ideas” statistics", ["initiator"]),
 ("adopt", "Adopt an idea as a project", ["organizer"]),
 ("create", "Create / edit / cancel project", ["organizer"]),
 ("review", "Approve or reject applicants", ["organizer"]),
 ("issue", "Issue volunteer certificate", ["organizer"]),
 ("team", "Manage company team (invite code)", ["organizer"]),
 ("users", "Manage users (create, edit, block, delete)", ["admin"]),
 ("content", "Manage projects and ideas", ["admin"]),
 ("stats", "View platform statistics", ["admin"]),
]
TOP, STEP = 150, 50
SYS_X1, SYS_X2 = 420, 980
CX = (SYS_X1 + SYS_X2) / 2
RX, RY = 225, 19
ypos = {u[0]: TOP + 40 + i * STEP for i, u in enumerate(UC)}
H = ypos["stats"] + 120
def mid(ids): return sum(ypos[i] for i in ids) / len(ids)
L_X, R_X, AW, AH = 100, 1070, 230, 54   # actor box left x, width, height
actors = {
 "guest": ("Guest (visitor)", L_X, mid(["browse", "register"]), False),
 "user": ("Registered user", L_X, mid(["reset", "vote"]), False),
 "volunteer": ("Volunteer", L_X, mid(["apply", "cert"]), False),
 "initiator": ("Initiator", L_X, ypos["myideas"] + 18, False),
 "email": ("Email service (SMTP)", R_X, mid(["verify", "reset"]), True),
 "organizer": ("Organizer", R_X, mid(["adopt", "team"]), False),
 "admin": ("Admin", R_X, mid(["users", "stats"]), False),
}
s = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" font-family="DejaVu Sans, Arial, sans-serif">',
     '<defs><marker id="gen" viewBox="0 0 20 20" refX="19" refY="10" markerWidth="16" markerHeight="16" orient="auto-start-reverse"><path d="M1,1 L19,10 L1,19 Z" fill="white" stroke="#2f6b4f" stroke-width="1.6"/></marker>'
     '<marker id="dep" viewBox="0 0 12 12" refX="11" refY="6" markerWidth="10" markerHeight="10" orient="auto"><path d="M1,1 L11,6 L1,11" fill="none" stroke="#555" stroke-width="1.4"/></marker></defs>',
     f'<rect width="{W}" height="{H}" fill="white"/>',
     f'<text x="{W/2}" y="52" text-anchor="middle" font-size="28" font-weight="bold" fill="#111">Helping Hands — Use-case diagram</text>',
     f'<text x="{W/2}" y="82" text-anchor="middle" font-size="15" fill="#666">7 actors · 22 use cases · hollow triangle = generalization: Volunteer, Initiator, Organizer and Admin are registered users</text>',
     f'<rect x="{SYS_X1}" y="{TOP - 20}" width="{SYS_X2 - SYS_X1}" height="{ypos["stats"] - TOP + 62}" rx="22" fill="none" stroke="{GREEN}" stroke-width="2"/>',
     f'<text x="{CX}" y="{TOP + 6}" text-anchor="middle" font-size="17" font-weight="bold" fill="{DARK}">Helping Hands system</text>']
# association lines first (under shapes)
for uid, label, acts in UC:
    y = ypos[uid]
    for a in acts:
        _, ax, ay, _ = actors[a]
        if ax < CX: s.append(f'<line x1="{ax + AW}" y1="{ay}" x2="{CX - RX}" y2="{y}" stroke="{GREY}" stroke-width="1.3"/>')
        else: s.append(f'<line x1="{ax}" y1="{ay}" x2="{CX + RX}" y2="{y}" stroke="{GREY}" stroke-width="1.3"/>')
# include: Register -> Verify email
s.append(f'<path d="M{CX + RX - 30},{ypos["register"] + 14} C{CX + RX + 70},{ypos["register"] + 10} {CX + RX + 70},{ypos["verify"] - 10} {CX + RX - 30},{ypos["verify"] - 14}" fill="none" stroke="{GREY}" stroke-width="1.3" stroke-dasharray="6,4" marker-end="url(#dep)"/>')
s.append(f'<text x="{CX + RX + 58}" y="{(ypos["register"] + ypos["verify"]) / 2 + 5}" font-size="12" fill="{GREY}">«include»</text>')
# generalization tree into "Registered user" (left side)
ux, uy = actors["user"][1], actors["user"][2]
trunk = 62
ty_top = TOP - 34
paths = [
 f'M{actors["volunteer"][1]},{actors["volunteer"][2]} H{trunk}',
 f'M{actors["initiator"][1]},{actors["initiator"][2]} H{trunk}',
 f'M{R_X + AW},{actors["admin"][2]} H{W - 40} V{ty_top} H{trunk}',
 f'M{R_X + AW},{actors["organizer"][2]} H{W - 40}',
]
for d in paths: s.append(f'<path d="{d}" fill="none" stroke="{GREEN}" stroke-width="1.6"/>')
s.append(f'<path d="M{trunk},{actors["initiator"][2]} V{ty_top}" fill="none" stroke="{GREEN}" stroke-width="1.6"/>')
s.append(f'<path d="M{trunk},{uy} H{ux}" fill="none" stroke="{GREEN}" stroke-width="1.6" marker-end="url(#gen)"/>')
# use cases
for uid, label, _ in UC:
    y = ypos[uid]
    s.append(f'<ellipse cx="{CX}" cy="{y}" rx="{RX}" ry="{RY}" fill="{UCF}" stroke="{DARK}" stroke-width="1.3"/>')
    s.append(f'<text x="{CX}" y="{y + 5}" text-anchor="middle" font-size="14" fill="#111">{label}</text>')
# actors: stick figure + name
for a, (label, ax, ay, ext) in actors.items():
    fill = "#eeeeee" if ext else SOFT
    s.append(f'<rect x="{ax}" y="{ay - AH/2}" width="{AW}" height="{AH}" rx="14" fill="{fill}" stroke="{DARK}" stroke-width="1.5"/>')
    fx, fy = ax + 26, ay
    s.append(f'<g stroke="{DARK}" stroke-width="1.6" fill="none"><circle cx="{fx}" cy="{fy - 13}" r="5"/><line x1="{fx}" y1="{fy - 8}" x2="{fx}" y2="{fy + 6}"/><line x1="{fx - 8}" y1="{fy - 3}" x2="{fx + 8}" y2="{fy - 3}"/><line x1="{fx}" y1="{fy + 6}" x2="{fx - 7}" y2="{fy + 16}"/><line x1="{fx}" y1="{fy + 6}" x2="{fx + 7}" y2="{fy + 16}"/></g>')
    s.append(f'<text x="{ax + AW/2 + 14}" y="{ay + 5}" text-anchor="middle" font-size="15" font-weight="bold" fill="#111">{label}</text>')
s.append('</svg>')
open("uc.svg", "w").write("\n".join(s))
print(W, H)
