import pytest

from apps.api.core import tx


@pytest.fixture(autouse=True)
def reset():
    import os

    assert os.environ["DB_NAME"] == "ezarch_test"
    with tx() as c:
        c.execute(
            "update audit_scope set domains=default,hidden=default,version=default"
        )
        c.execute(
            "truncate business_processes,process_revisions,process_disruptions,expense_contract_allocations,invoice_reconciliations,alias_decisions,assistant_snapshots,incident_evidence,directory_groups,feed_settings,feed_snapshots,initiatives,license_reviews,finance_scopes,owner_requests,comment_receipts,call_samples,org,route_links,peer_reviews,change_history,source_bindings,import_evidence,import_profiles,incident_effects,operational_links,placements,assignments,people,saved_views,documents,saving_proofs,schedules,review_tasks,attestations,aliases,directory,signatures,principals,web_sessions,incident_paths,allocations,expenses,job_log,contract_versions,outbox,instances,incident,costs,licenses,functions,scenarios,proposals,sources,changes,events,systems,flows,fields,mapping,jobs,applied restart identity"
        )
