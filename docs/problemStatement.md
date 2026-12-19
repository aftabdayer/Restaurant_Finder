# AI-Powered Restaurant Recommendation System (Zomato Use Case)

## Project Context & Overview

This project is an AI-powered restaurant recommendation service inspired by Zomato. Its core purpose is to intelligently suggest restaurants tailored to a user's preferences by combining structured filtering over a real-world restaurant dataset with Large Language Model (LLM) reasoning to rank options and generate personalized, human-like explanations.

---

## Objective

Design and implement an end-to-end application that:

1. **Collects user preferences** across structured and qualitative dimensions (location, budget, cuisine, minimum rating, and additional preferences).
2. **Uses a real-world restaurant dataset** sourced from Hugging Face.
3. **Leverages an LLM** to rank candidate restaurants and produce personalized, natural-language recommendations and explanations.
4. **Presents clear, useful results** to the user in a structured format.

---

## Data Source

- **Dataset:** [`ManikaSaini/zomato-restaurant-recommendation`](https://huggingface.co/datasets/ManikaSaini/zomato-restaurant-recommendation) on Hugging Face
- **Key Fields to Extract:** Restaurant name, location, cuisine, estimated cost, rating, and related descriptive attributes.

---

## System Workflow & Architecture

### 1. Data Ingestion
- Load the Zomato restaurant dataset from Hugging Face (`ManikaSaini/zomato-restaurant-recommendation`).
- Preprocess and clean records, extracting relevant fields such as restaurant name, location, cuisine, cost, and rating.

### 2. User Input
Capture user preferences including:
- **Location:** City or area (e.g., Delhi, Bangalore)
- **Budget:** Price tier (`low`, `medium`, `high`)
- **Cuisine:** Preferred cuisine types (e.g., Italian, Chinese)
- **Minimum Rating:** Minimum acceptable rating threshold
- **Additional Preferences:** Qualitative or situational requirements (e.g., family-friendly, quick service)

### 3. Integration Layer
- Filter and prepare candidate restaurants from the preprocessed dataset according to the user's preferences.
- Format the filtered, structured restaurant data into a prompt tailored for LLM reasoning and ranking.

### 4. Recommendation Engine
Use the LLM to:
- **Rank** the filtered candidate restaurants by overall fit against the user's preferences.
- **Explain** why each recommended restaurant matches the user's request.
- **Summarize** the top choices (optional) to help the user compare options quickly.

### 5. Output Display
Present the top recommendations in a clean, user-friendly layout showing:
- **Restaurant Name**
- **Cuisine**
- **Rating**
- **Estimated Cost**
- **AI-Generated Explanation**
