# AXEL EVOLVE

> A self-evolving AI agent system with dynamic skill acquisition, multi-agent orchestration, evaluation, and continuous improvement.

## Overview

**AXEL EVOLVE** is an AI agent system designed to evolve its capabilities over time.

The project explores how AI agents can:

- Acquire and develop new skills dynamically
- Orchestrate multiple agents to solve complex tasks
- Evaluate their own outputs and behavior
- Learn from evaluation results
- Continuously improve their capabilities

## Core Idea

Traditional AI agents generally operate with a fixed set of capabilities.
The goal is to create an agent system that can progressively improve rather than remaining limited to its initial capabilities.

## Skill Acquisition

When task analysis identifies a missing skill, the system makes up to three
acquisition attempts. It asks Ollama to find documentation pages, fetches only
public HTTPS URLs, and generates a `SKILL.md` containing the instructions and
source URLs. After a successful acquisition, it generates the corresponding
agent and analyzes the task again. If acquisition fails, execution continues
with available agents and reports any incomplete subtasks.

When a low-confidence response is rejected, the system asks for written
feedback, saves reusable refinements to the skills used for the response,
passes the feedback to those agents, and reruns the subtasks. It allows up to
five feedback-driven reruns before keeping the latest response.

Key Features
🧠 Dynamic Skill Acquisition
🤖 Multi-Agent Orchestration
📊 Agent Evaluation
🔄 Continuous Improvement
🛠️ Extensible Agent Architecture
Architecture

Architecture details will be documented as the system evolves.

<img width="2834" height="3975" alt="Axel Evolve_v2" src="https://github.com/user-attachments/assets/cb289ebb-4316-4dad-ae3b-5276eaf97290" />

Tech Stack

To be documented based on the current implementation.

Project Structure

To be documented based on the current implementation.

Getting Started
Prerequisites

Requirements will be added based on the current implementation.
