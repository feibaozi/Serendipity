import json
from pathlib import Path
from test_method_sandbox_integration import runtime


def test_shared_files_are_writable_only_inside_library(runtime,tmp_path,monkeypatch):
    from app.research_lab import single_agent_shared as shared
    from app.research_lab.single_agent_project import Project
    monkeypatch.setattr(shared,'ROOT',tmp_path/'shared')
    client,image=runtime
    first=Project(tmp_path/'one',client,{'image_id':client.images.get(image).id})
    second=Project(tmp_path/'two',client,first.environment)
    try:
        assert first.backend.write('/library/data-notes/example.md','Observed scope only').error is None
        assert 'Observed scope only' in str(second.backend.read('/library/data-notes/example.md').file_data)
        assert first.backend.execute('touch /inputs/forbidden').exit_code!=0
        assert first.backend.execute('touch /results/forbidden').exit_code!=0
        assert first.backend.execute('touch /host-file').exit_code!=0
        assert not first.backend.upload_files([('/library/data-notes/extra.txt',b'file')])[0].error
        assert second.backend.download_files(['/library/data-notes/extra.txt'])[0].content==b'file'
        assert second.backend.execute('test ! -e /var/run/docker.sock && test ! -e /source && test ! -e /requests').exit_code==0
        reopened=Project(tmp_path/'two',client,first.environment)
        assert reopened.backend.id==second.backend.id
    finally:
        first.dispose();second.dispose()


def test_identical_trial_reuses_across_sessions_and_changed_method_does_not(runtime,tmp_path,monkeypatch):
    from app.research_lab import single_agent_shared as shared
    from app.research_lab import single_agent_project as projects
    monkeypatch.setattr(shared,'ROOT',tmp_path/'shared')
    client,image=runtime
    first=projects.Project(tmp_path/'one',client,{'image_id':client.images.get(image).id})
    second=projects.Project(tmp_path/'two',client,first.environment)
    method="from pathlib import Path\ndef run(inputs,output_dir):\n    Path(output_dir,'answer.txt').write_text(Path(inputs['sample']).read_text())\n"
    try:
        for project in [first,second]:
            assert project.backend.write('/workspace/method/method.py',method).error is None
            assert project.backend.write('/workspace/samples/value.txt','invented value').error is None
            assert project.backend.write('/workspace/checks.py',"from pathlib import Path\nassert Path(output_dir,'answer.txt').read_text()=='invented value'\n").error is None
        original=first.trial({'sample':'samples/value.txt'},'checks.py')
        assert original['executed'] and not original['reused']
        with monkeypatch.context() as patch:
            patch.setattr(projects,'DockerSandbox',lambda *a,**k: (_ for _ in ()).throw(AssertionError('matching trial must not execute again')))
            reused=second.trial({'sample':'samples/value.txt'},'checks.py')
        assert reused['reused'] and not reused['executed']
        assert second.current_trial()['response']['reused']
        assert second.backend.download_files(['/workspace/trial-output/answer.txt'])[0].content==b'invented value'
        second.backend.edit('/workspace/method/method.py','from pathlib import Path','from pathlib import Path\n# changed implementation')
        assert second.current_trial() is None
        changed=second.trial({'sample':'samples/value.txt'},'checks.py')
        assert changed['executed'] and not changed['reused']
    finally:
        first.dispose();second.dispose()
