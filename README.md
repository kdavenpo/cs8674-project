# CS 8674 Master's Project

Derives microservice boundaries from one class graph twice, once weighted by static code structure and once by runtime traffic, then measures whether an expert reconciliation of the two improves on either.

**Status:** in development. Build Oct–Nov 2026, experiments Nov 2026, final paper Dec 2026.

## Background

Katie Davenport · Khoury College, Northeastern University · advisor: Prof. Yvonne Coady.
The literature review and design proposal define the approach, the three research questions, and the evaluation plan.

Subject system: Spring PetClinic, split into two services over one shared schema.

## Requirements

| | Version |
|---|---|
| Java (default) | Temurin JDK 17.0.20.1 |
| Java (parser) | Temurin JDK 11.0.32.1 |
| Maven | 3.10.0 |
| Python | 3.12.10 |
| Docker Compose | v5.5.1 |

Maven reads `JAVA_HOME`. Set it to the JDK 11 path in the shell where you build the static analysis service; everything else uses 17

## Setup

TODO

## Usage

TODO

## Results

TODO
