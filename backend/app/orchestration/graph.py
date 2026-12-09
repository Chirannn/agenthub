"""Compiled LangGraph multi-agent workflow graph builder."""

from langgraph.graph import END, START, StateGraph

from app.orchestration.nodes import WorkflowNodes
from app.orchestration.router import (
    route_after_approval,
    route_after_dispatch,
    route_after_manager,
    route_after_plan_validation,
    route_after_verification,
)
from app.orchestration.state import WorkflowState


def build_workflow_graph(nodes: WorkflowNodes, *, checkpointer):
    """Build and compile the AgentHub LangGraph StateGraph with conditional routing."""
    builder = StateGraph(WorkflowState)

    builder.add_node("manager_node", nodes.manager_node)
    builder.add_node("clarification_gate", nodes.clarification_gate)
    builder.add_node("planner_node", nodes.planner_node)
    builder.add_node("validate_plan_node", nodes.validate_plan_node)
    builder.add_node("approval_gate", nodes.approval_gate)
    builder.add_node("dispatch_node", nodes.dispatch_node)
    builder.add_node("replan_node", nodes.replan_node)
    builder.add_node("pause_gate", nodes.pause_gate)
    builder.add_node("aggregate_node", nodes.aggregate_node)
    builder.add_node("verify_node", nodes.verify_node)
    builder.add_node("revision_node", nodes.revision_node)
    builder.add_node("finalize_node", nodes.finalize_node)

    builder.add_edge(START, "manager_node")
    builder.add_conditional_edges(
        "manager_node",
        route_after_manager,
        {
            "clarification_gate": "clarification_gate",
            "planner_node": "planner_node",
            "finalize_node": "finalize_node",
        },
    )
    builder.add_edge("clarification_gate", "planner_node")
    builder.add_edge("planner_node", "validate_plan_node")
    builder.add_conditional_edges(
        "validate_plan_node",
        route_after_plan_validation,
        {
            "approval_gate": "approval_gate",
            "dispatch_node": "dispatch_node",
            "finalize_node": "finalize_node",
        },
    )
    builder.add_conditional_edges(
        "approval_gate",
        route_after_approval,
        {
            "dispatch_node": "dispatch_node",
            "finalize_node": "finalize_node",
        },
    )
    builder.add_conditional_edges(
        "dispatch_node",
        route_after_dispatch,
        {
            "pause_gate": "pause_gate",
            "replan_node": "replan_node",
            "aggregate_node": "aggregate_node",
            "finalize_node": "finalize_node",
        },
    )
    builder.add_edge("replan_node", "dispatch_node")
    builder.add_edge("pause_gate", "dispatch_node")
    builder.add_edge("aggregate_node", "verify_node")
    builder.add_conditional_edges(
        "verify_node",
        route_after_verification,
        {
            "finalize_node": "finalize_node",
            "approval_gate": "approval_gate",
            "revision_node": "revision_node",
        },
    )
    builder.add_edge("revision_node", "dispatch_node")
    builder.add_edge("finalize_node", END)

    return builder.compile(checkpointer=checkpointer)
