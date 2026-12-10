import pytest

from app.db import connection
from app.object_graph import cards, network
from test_matching_network import world, subject, claim, write, request
from test_object_profiles import write as write_profile


def test_missing_card_blocks_publication_without_model(subject, monkeypatch):
    write_profile(subject, claims=[claim()])
    monkeypatch.setattr(cards, 'ensure_card', lambda *a, **kw: pytest.fail('read-only gate generated card'))
    conn = connection.get_conn()
    try:
        with pytest.raises(ValueError, match='network_card_not_ready'):
            network.publish_network(conn, request(subject))
        assert conn.execute('SELECT count(*) FROM matching_network_snapshot_v2').fetchone()[0] == 0
    finally:
        conn.close()


def test_old_card_cannot_publish_new_profile(subject):
    write(subject, claims=[claim()])
    write_profile(subject, 1, [claim('New use')])
    conn = connection.get_conn()
    try:
        with pytest.raises(ValueError, match='network_card_not_ready'):
            network.publish_network(conn, request(subject))
    finally:
        conn.close()


def test_current_runtime_rejects_deleted_card_and_historical_read_survives(subject):
    write(subject, claims=[claim()])
    conn = connection.get_conn()
    try:
        snapshot = network.publish_network(conn, request(subject))['snapshot']
        network.validate_current(conn, snapshot)
        conn.execute('DELETE FROM object_navigation_card_v2')
        conn.commit()
        assert network.read_network(conn, snapshot['network_id']) == snapshot
        with pytest.raises(ValueError, match='network_card_not_ready'):
            network.validate_current(conn, snapshot)
    finally:
        conn.close()
