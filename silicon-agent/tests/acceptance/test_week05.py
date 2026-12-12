"""Bounded offline W05 acceptance. Real Bridge/lifecycle acceptance is in W06.

No paid endpoint, temporary credential file or upstream network is used here.
"""
import asyncio
import json
from pathlib import Path

from silicon_agent.contracts.config import LLMProfile
from silicon_agent.llm.budget import SharedBudget
from silicon_agent.llm.config import load_profiles
from silicon_agent.llm.facade import LLMFacade
from silicon_agent.llm.provider import ProviderFailure, ProviderResult

CANDIDATES = [dict(action='vote', proposal_id='p', vote='yes'),
              dict(action='vote', proposal_id='p', vote='abstain')]


def decide(facade, agent='a'):
    return facade.decide(run_id='w05', request_id=agent, agent_id=agent,
                         sim_time=0., topic_id='topic', candidates=CANDIDATES,
                         fallback=CANDIDATES[1])


def profile(**values):
    return LLMProfile(enabled=True, provider='offline-controlled', model='offline', **values)


def test_timeout_is_nonblocking_and_fallback_is_labeled():
    async def scenario():
        entered = asyncio.Event()
        class Slow:
            async def generate(self, request):
                entered.set()
                await asyncio.Event().wait()
        budget = SharedBudget()
        facade = LLMFacade(profile(timeout_wall_seconds=.03), budget, Slow())
        task = asyncio.create_task(decide(facade))
        await entered.wait()  # caller/event loop still runs while the provider is pending
        assert not task.done()
        result = await task
        assert result.source == 'llm_fallback' and result.payload == CANDIDATES[1]
        assert result.reasons == ('timeout',)
        assert budget.active == 0 and budget.attempts_for('w05') == 1
        assert result.call_records[0].input_tokens is None
    asyncio.run(scenario())


def test_shared_budget_concurrency_and_at_most_one_retry():
    async def scenario():
        class RetryOnce:
            def __init__(self):
                self.calls, self.active, self.maximum = {}, 0, 0
            async def generate(self, request):
                who = request.context.agent_id
                self.calls[who] = self.calls.get(who, 0) + 1
                self.active += 1
                self.maximum = max(self.maximum, self.active)
                try:
                    await asyncio.sleep(0)
                    if self.calls[who] == 1:
                        raise ProviderFailure('rate_limit', True)
                    return ProviderResult(json.dumps(dict(run_id='w05', request_id=who,
                        agent_id=who, topic_id='topic', candidate_index=0)), 10, 4)
                finally:
                    self.active -= 1
        provider = RetryOnce()
        budget = SharedBudget(max_attempts_per_run=3)
        facades = [LLMFacade(profile(driver=driver), budget, provider)
                   for driver in ('openai', 'anthropic')]
        results = await asyncio.gather(*(decide(f, a) for f, a in zip(facades, ('a', 'b'))))
        assert provider.maximum <= 2 and all(n <= 2 for n in provider.calls.values())
        assert budget.attempts_for('w05') == sum(provider.calls.values()) == 3
        assert sorted(r.source for r in results) == ['llm', 'llm_fallback']
        assert budget.active == 0
    asyncio.run(scenario())


def test_three_driver_template_is_default_off_without_network():
    async def scenario():
        profiles = load_profiles(Path(__file__).resolve().parents[2] / 'configs/llm.example.toml')
        assert {p.driver for p in profiles.values()} == {'openai', 'anthropic', 'google-genai'}
        class Never:
            async def generate(self, request):
                raise AssertionError('default-off must not invoke any provider')
        for entry in profiles.values():
            assert entry.enabled is False
            result = await decide(LLMFacade(entry, provider=Never()))
            assert result.reasons == ('disabled',) and result.call_records == ()
    asyncio.run(scenario())


def test_spoofed_identity_falls_back_without_persisting_reply():
    async def scenario():
        class Forged:
            async def generate(self, request):
                return ProviderResult(json.dumps(dict(run_id='FORGED_SENTINEL', request_id='a',
                    agent_id='a', topic_id='topic', candidate_index=0)), 10, 4)
        result = await decide(LLMFacade(profile(), provider=Forged()))
        assert result.source == 'llm_fallback' and result.payload == CANDIDATES[1]
        assert result.reasons == ('invalid_output',) and len(result.call_records) == 1
        record = result.call_records[0]
        assert len(type(record).model_fields) == 15 and record.accepted_at_sim_time is None
        assert 'FORGED_SENTINEL' not in json.dumps(record.model_dump(mode='json'))
    asyncio.run(scenario())
