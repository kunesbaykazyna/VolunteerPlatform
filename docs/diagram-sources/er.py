# ER diagram generated from the real schema (columns selected for readability; all keys included)
T = {
 "users": [("user_id","PK"),("full_name",""),("email","UQ"),("password_hash",""),("role",""),("is_active",""),("email_verified",""),("avatar_url",""),("created_at","")],
 "volunteer_profiles": [("user_id","PK, FK"),("skills",""),("bio",""),("phone","")],
 "organization_profiles": [("user_id","PK, FK"),("organization_id","FK"),("company_name",""),("website","")],
 "auth_tokens": [("token_id","PK"),("user_id","FK"),("purpose",""),("token_hash","UQ"),("expires_at",""),("used_at","")],
 "organizations": [("organization_id","PK"),("company_name",""),("description",""),("website",""),("invite_code","UQ"),("created_at","")],
 "organization_members": [("member_id","PK"),("organization_id","FK"),("user_id","FK, UQ"),("org_role",""),("status",""),("joined_at","")],
 "projects": [("project_id","PK"),("organizer_id","FK"),("organization_id","FK"),("title",""),("category",""),("city",""),("start_datetime",""),("end_datetime",""),("max_capacity",""),("status",""),("applications_open","")],
 "registrations": [("registration_id","PK"),("user_id","FK"),("project_id","FK"),("status",""),("motivation",""),("hours_contributed",""),("registered_at","")],
 "certificates": [("certificate_id","PK"),("registration_id","FK, UQ"),("volunteer_id","FK"),("project_id","FK"),("issued_by","FK"),("hours",""),("certificate_code","UQ"),("issued_at","")],
 "project_ideas": [("idea_id","PK"),("author_id","FK"),("adopted_by_organizer_id","FK"),("created_project_id","FK"),("title",""),("category",""),("city",""),("status",""),("votes_count","")],
 "idea_votes": [("vote_id","PK"),("idea_id","FK"),("user_id","FK"),("created_at","")],
}
GREEN, DARK, SOFT, LINE = "#2f6b4f", "#1f3a2e", "#e7f1ea", "#9bb5a6"
def table(name, cols):
    rows = "".join(
        f'<TR><TD ALIGN="LEFT" PORT="{c}" BGCOLOR="{"#fdf6e3" if "PK" in k else "white"}">'
        f'<FONT FACE="DejaVu Sans" POINT-SIZE="11">{"<B>" if "PK" in k else ""}{c}{"</B>" if "PK" in k else ""}</FONT></TD>'
        f'<TD ALIGN="LEFT" PORT="{c}_r" BGCOLOR="{"#fdf6e3" if "PK" in k else "white"}"><FONT FACE="DejaVu Sans" POINT-SIZE="10" COLOR="{GREEN}">{("<B>"+k+"</B>") if k else " "}</FONT></TD></TR>'
        for c, k in cols)
    return (f'<<TABLE BORDER="1" CELLBORDER="0" CELLSPACING="0" CELLPADDING="5" COLOR="{LINE}">'
            f'<TR><TD COLSPAN="2" BGCOLOR="{GREEN}"><FONT FACE="DejaVu Sans" COLOR="white" POINT-SIZE="13"><B>{name}</B></FONT></TD></TR>{rows}</TABLE>>')
# (child, child_col, parent, parent_col, child_end, parent_end, label)
ONE, ZONE, MANY, ZMANY = "teetee", "teeodot", "crowtee", "crowodot"
R = [
 ("volunteer_profiles","user_id","users","user_id", ZONE, ONE, "1 : 1"),
 ("organization_profiles","user_id","users","user_id", ZONE, ONE, "1 : 1"),
 ("auth_tokens","user_id","users","user_id", ZMANY, ONE, "1 : N"),
 ("organization_members","user_id","users","user_id", ZONE, ONE, "1 : 1"),
 ("organization_members","organization_id","organizations","organization_id", ZMANY, ONE, "1 : N"),
 ("projects","organizer_id","users","user_id", ZMANY, ONE, "1 : N"),
 ("projects","organization_id","organizations","organization_id", ZMANY, ZONE, "1 : N"),
 ("registrations","user_id","users","user_id", ZMANY, ONE, "N : M"),
 ("registrations","project_id","projects","project_id", ZMANY, ONE, "N : M"),
 ("certificates","registration_id","registrations","registration_id", ZONE, ONE, "1 : 1"),
 ("certificates","project_id","projects","project_id", ZMANY, ONE, "1 : N"),
 ("project_ideas","author_id","users","user_id", ZMANY, ONE, "1 : N"),
 ("project_ideas","created_project_id","projects","project_id", ZONE, ZONE, "1 : 1"),
 ("idea_votes","idea_id","project_ideas","idea_id", ZMANY, ONE, "N : M"),
 ("idea_votes","user_id","users","user_id", ZMANY, ONE, "N : M"),
]
out = ['digraph ER {', 'graph [rankdir=LR, splines=spline, nodesep=0.35, ranksep=1.4, bgcolor="white", pad=0.4, fontname="DejaVu Sans",',
       f' label=<<FONT POINT-SIZE="22" FACE="DejaVu Sans"><B>Helping Hands — ER diagram</B></FONT><BR/><FONT POINT-SIZE="12" FACE="DejaVu Sans" COLOR="#666666">PostgreSQL · 11 tables · PK = primary key, FK = foreign key, UQ = unique · crow\'s foot = "many", bar = "one", circle = "optional"</FONT><BR/> >, labelloc=t];',
       'node [shape=plain];', f'edge [color="{DARK}", penwidth=1.3, dir=both, fontname="DejaVu Sans", fontsize=10, fontcolor="{GREEN}"];']
for n, c in T.items(): out.append(f'{n} [label={table(n, c)}];')
for ch, cc, pa, pc, ce, pe, lab in R:
    out.append(f'{pa}:{pc}_r:e -> {ch}:{cc}:w [arrowtail={pe}, arrowhead={ce}];')
out.append('{rank=same; users; organizations;}')
out.append('{rank=same; volunteer_profiles; organization_profiles; auth_tokens; organization_members; projects;}')
out.append('{rank=same; registrations; project_ideas;}')
out.append('{rank=same; certificates; idea_votes;}')
out.append('users -> organizations [style=invis];')
out.append('}')
open("er.dot","w").write("\n".join(out))
