---
name: course-project-deliverables
description: >-
  Enforces mandatory course project deliverables checklist before generating or
  submitting any final Report (.docx/.pdf) or Presentation (.pptx). Use when
  preparing, reviewing, or generating the course project report, slides, or
  submission package.
---

# Course Project Deliverables Checklist

This skill defines the mandatory quality and completeness gate for the course project's **Complete Report** (`.docx` or `.pdf`), **Presentation** (`.pptx`), and **Accompanying Submission Package**.

Pair this skill with:
- `.agents/skills/docx/SKILL.md` and `.agents/skills/officecli-academic-paper/SKILL.md` for `.docx` generation, IEEE citations, numbered equations, and figure/table cross-references.
- `.agents/skills/pdf/SKILL.md` for `.pdf` generation/inspection.
- `.agents/skills/pptx/SKILL.md` for `.pptx` slide generation and visual verification.

---

## Strict Anti-Fabrication Rule

**NEVER invent or fabricate missing project data.**
Do not make up student names, IDs, emails, simulation results, input/output signals, evaluation metrics, or application screenshots. If any mandatory item below is missing from the repository or user-provided materials, **stop and ask the user** for the exact missing data before generating the final deliverable.

---

## 1. Complete Report Checklist (`.docx` or `.pdf`)

Verify every item below is present and complete:

- [ ] **Cover Page**:
  - Project Name
  - Every team member's **Full Name**, **Student ID**, and **Email**
- [ ] **Problem / Clear Need**:
  - Clear explanation of the real-world problem/need the application addresses
  - What distinguishes/differentiates this solution
- [ ] **Design**:
  - Complete system design following the course methodology (Architecture, Workflow, Diagrams)
- [ ] **Multimedia**:
  - Appropriate embedded visuals (images, system diagrams) and/or explicit references to project video/audio content
- [ ] **Software & Algorithms**:
  - **Self-developed algorithms**: Explanation of the core idea and step-by-step logic using **Pseudocode** or **Flowchart**
  - **Published / prior algorithms**: Brief description of any established algorithms applied, with IEEE citations
  - **External libraries & third-party code**: Complete list of libraries, frameworks, and external code used, with details and IEEE references
- [ ] **Tasks to be Performed**:
  - Accurate, structured breakdown of all tasks executed in the project
- [ ] **Evaluation Method**:
  - Clear definition of how the system/technique is tested and evaluated
  - Concrete performance metrics and evaluation criteria
- [ ] **Code & Simulation**:
  - Relevant source code excerpts / structure
  - Simulation or execution results explicitly showing **Inputs & Outputs signals**
- [ ] **App Screenshots**:
  - Real screenshots of the application running (no mockups passed off as live runs)
- [ ] **References (IEEE Format)**:
  - All sources cited in the text listed in **IEEE** citation format (`[1]`, `[2]`, ...)
  - Consistent figure/table numbering (`Fig. 1`, `Table I`, etc.) and numbered equations where applicable

---

## 2. Presentation Checklist (`.pptx`)

Verify every item below before finalizing the slide deck:

- [ ] Covers all sections and tasks from the Complete Report consistently (Title/Team, Problem, Design/Architecture, Algorithms & Libraries, Tasks, Evaluation, Code & Simulation I/O, Live Screenshots, References)
- [ ] Includes real application **Screenshots** and clear **Architecture/Workflow Diagrams**
- [ ] Uses consistent **IEEE** references for external work, algorithms, and libraries
- [ ] Visually inspected (converted to images/PDF and checked for text overlap, clipping, or readability issues per `pptx` skill)

---

## 3. Accompanying Submission Deliverables (Verification & Reminder)

Before final course submission, remind the user and verify readiness of:

- [ ] **Full Project Archive (`.zip`)**: Complete, clean copy of the project repository compressed as a `.zip` file (excluding unnecessary temporary/venv artifacts if required by course rules)
- [ ] **Live Demo Plan**: Confirmed working application on a target machine with a rehearsed demonstration flow
- [ ] **Introductory Project Video**: Recorded/prepared overview video introducing the project
