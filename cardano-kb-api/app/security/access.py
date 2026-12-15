"""Server-side knowledge classification and scope -> data-class grants.

Classification follows the handover (security/ACCESS_CONTROL_MATRIX.csv, BridgeBot _KB_TICKET_SOLUTION_SQL).
It is computed in SQL from the stored row, never from client input, and is applied inside candidate queries.
"""

# BridgeBot's exact ticket-solution rule (queries ANL-01, RES-07, STR-08). Determines `kind`.
TICKET_SQL = (
    "(COALESCE(s.url,'') ~ '^https://[A-Za-z0-9-]+\\.zendesk\\.com/agent/tickets/[0-9]+$' "
    "OR EXISTS (SELECT 1 FROM unnest(COALESCE(s.tags,'{}'::text[])) t WHERE t LIKE 'zendesk-ticket-%'))"
)

# Fail-closed additions for customer conversations that are named by convention only
# ("[DSC] ..." Discord conversations, "Conversation with ..." Zendesk threads), plus any zendesk-tagged row.
CUSTOMER_HINT_SQL = (
    "(s.title LIKE '[DSC]%' OR s.title ILIKE 'Conversation with %' "
    "OR EXISTS (SELECT 1 FROM unnest(COALESCE(s.tags,'{}'::text[])) t WHERE t = 'zendesk' OR t LIKE 'zendesk-%'))"
)

KIND_SQL = f"(CASE WHEN {TICKET_SQL} THEN 'ticket_solution' ELSE s.type END)"

DATA_CLASS_SQL = (
    f"(CASE WHEN {TICKET_SQL} OR {CUSTOMER_HINT_SQL} THEN 'customer_ticket_solution' "
    "WHEN s.type = 'url' THEN 'public_web' "
    "WHEN s.type = 'faq' THEN 'org_faq' "
    "WHEN s.type = 'tech_note' THEN 'internal_tech_note' "
    "WHEN s.type = 'document' THEN 'uploaded_document' "
    "ELSE 'unclassified' END)"
)

SCOPE_CLASSES = {
    "kb.read": ("public_web", "org_faq"),
    "kb.internal": ("internal_tech_note", "uploaded_document"),
    "kb.restricted": ("customer_ticket_solution",),
}
ALL_SCOPES = ("kb.read", "kb.internal", "kb.restricted", "kb.export", "kb.admin")
DATA_CLASSES = ("public_web", "org_faq", "internal_tech_note", "uploaded_document", "customer_ticket_solution", "unclassified")


def classes_for_scopes(scopes) -> list[str]:
    """'unclassified' is never granted: records that cannot be classified reliably are denied."""
    out: list[str] = []
    for scope in scopes:
        out.extend(SCOPE_CLASSES.get(scope, ()))
    return sorted(set(out))
