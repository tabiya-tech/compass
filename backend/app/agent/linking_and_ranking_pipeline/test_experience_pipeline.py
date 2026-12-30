from typing import Optional
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.agent.experience.work_type import WorkType
from app.agent.linking_and_ranking_pipeline import ExperiencePipeline, ExperiencePipelineConfig
from app.agent.linking_and_ranking_pipeline.cluster_responsibilities_tool.cluster_responsibilties_tool import Cluster, \
    ClusterResponsibilitiesResponse
from app.agent.linking_and_ranking_pipeline.infer_occupation_tool.infer_occupation_tool import InferOccupationToolOutput
from app.agent.linking_and_ranking_pipeline.pick_top_skills_tool import PickTopSkillsToolOutput
from app.agent.linking_and_ranking_pipeline.skill_linking_tool.skills_linking_tool import SkillsLinkingToolOutput
from app.countries import Country
from app.vector_search.esco_entities import SkillEntity

_PIPELINE_MODULE = "app.agent.linking_and_ranking_pipeline.experience_pipeline"


def _get_skill(label: str) -> SkillEntity:
    return SkillEntity(id=label, UUID=label, preferredLabel=label, altLabels=[], description="",
                       skillType="skill/competence", score=0.9)


def _get_pipeline(*, responsibilities: list[str], skill: SkillEntity) -> tuple[ExperiencePipeline, AsyncMock]:
    """
    Get a pipeline whose tools make no external calls, and the mock of the tool that infers the occupations.
    The pipeline groups the responsibilities into one cluster, and links and picks the given skill for it.
    """
    with patch(f"{_PIPELINE_MODULE}.ClusterResponsibilitiesTool") as mock_cluster_tool, \
            patch(f"{_PIPELINE_MODULE}.InferOccupationTool") as mock_infer_occupation_tool, \
            patch(f"{_PIPELINE_MODULE}.SkillLinkingTool") as mock_skill_linking_tool, \
            patch(f"{_PIPELINE_MODULE}.PickTopSkillsTool") as mock_pick_top_skills_tool:
        mock_cluster_tool.return_value.execute = AsyncMock(return_value=ClusterResponsibilitiesResponse(
            clusters=[Cluster(cluster_name="foo cluster", responsibilities=responsibilities)], llm_stats=[]))
        mock_infer_occupations = AsyncMock(return_value=InferOccupationToolOutput(
            contextual_titles=["foo title"], esco_occupations=[], responsibilities=responsibilities, llm_stats=[]))
        mock_infer_occupation_tool.return_value.execute = mock_infer_occupations
        mock_skill_linking_tool.return_value.execute = AsyncMock(
            return_value=SkillsLinkingToolOutput(top_skills=[skill], llm_stats=[]))
        mock_pick_top_skills_tool.return_value.execute = AsyncMock(
            return_value=PickTopSkillsToolOutput(picked_skills=[skill], remaining_skills=[], llm_stats=[]))
        pipeline = ExperiencePipeline(config=ExperiencePipelineConfig(), search_services=MagicMock())
    return pipeline, mock_infer_occupations


class TestExperiencePipeline:
    """
    Tests for the experience pipeline
    """

    @pytest.mark.asyncio
    @pytest.mark.parametrize("given_work_type, expected_traced_work_type", [
        (None, None),
        (WorkType.SELF_EMPLOYMENT, "SELF_EMPLOYMENT"),
    ], ids=["without a work type", "with a work type"])
    async def test_execute_returns_the_top_skills(self,
                                                  given_work_type: Optional[WorkType],
                                                  expected_traced_work_type: Optional[str]):
        # GIVEN an experience with responsibilities, with or without a work type
        given_responsibilities = ["I sell tomatoes"]
        # AND a pipeline that links the responsibilities to a skill
        given_skill = _get_skill("sell products")
        given_pipeline, mock_infer_occupations = _get_pipeline(responsibilities=given_responsibilities, skill=given_skill)

        # WHEN the pipeline is executed for the given experience
        with patch(f"{_PIPELINE_MODULE}.traced_observation") as mock_traced_observation:
            actual_response = await given_pipeline.execute(
                experience_title="Selling tomatoes",
                responsibilities=given_responsibilities,
                company_name=None,
                country_of_interest=Country.KENYA,
                work_type=given_work_type,
            )

        # THEN expect the linked skill to be returned as a top skill
        assert actual_response.top_skills == [given_skill]
        # AND the given work type to be used to infer the occupations
        assert mock_infer_occupations.await_args.kwargs["work_type"] == given_work_type
        # AND the name of the work type to be traced, if there is one
        assert mock_traced_observation.call_args.kwargs["metadata"]["work_type"] == expected_traced_work_type
