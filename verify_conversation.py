"""Interactive live-provider smoke check on a disposable demo database.

Run from the project folder: python verify_conversation.py
Type your own questions. No built-in answers, no approval calls, no key output.
"""
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from fastapi.testclient import TestClient
from app import create_app
from opsledger.config import Settings


def main():
    settings=Settings.from_env()
    if not settings.llm_api_key.strip():
        print('Set LLM_API_KEY in .env first. No credentials will be printed.')
        return 1
    with TemporaryDirectory() as folder:
        config=replace(settings,database_url='sqlite:///'+str(Path(folder)/'live_chat.db'),require_llm=True,backup_api_key='')
        with TestClient(create_app(config)) as client:
            client.post('/api/session',json={}).raise_for_status()
            print('Live primary model:',config.llm_model)
            print('Type any question; :quit exits. Uses a fresh, temporary demo database.')
            while True:
                try: message=input('\nYou: ').strip()
                except (EOFError,KeyboardInterrupt): break
                if message==':quit': break
                if not message: continue
                result=client.post('/api/chat',json={'message':message,'chaos':False})
                if result.status_code!=200:
                    print('Request failed:',result.status_code,result.json().get('detail',''))
                    continue
                response=result.json()
                print('OpsLedger:',response['text'])
                audit=next((x for x in reversed(response.get('trace',[])) if x.get('step')=='customer_response'),{})
                plan=next((x for x in response.get('trace',[]) if x.get('step')=='plan'),{})
                print('Trace:',response['mode'],'|',plan.get('output',{}).get('intent','?'),'|',audit.get('status','verified backend response'))
                print('Escalated:',bool(response.get('escalated')),'| Approval proposed:',bool(response.get('approval')))
                # This script deliberately never calls the confirmation endpoint.
    return 0


if __name__=='__main__': raise SystemExit(main())
