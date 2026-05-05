"""
tailor_resume.py - Uses Gemini API with Fallback, Exponential Backoff, and Rate Limiting
"""
import json
import os
import asyncio
from pathlib import Path
from datetime import datetime
from dotenv import load_dotenv
from google import genai

load_dotenv(Path(__file__).parent.parent.parent / ".env")
BASE_DIR = Path(__file__).parent.parent.parent
client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))

def load_resume():
    with open(BASE_DIR / "resume" / "master_resume.json") as f:
        return json.load(f)

import math

def cosine_similarity(vec1, vec2):
    dot = sum(a * b for a, b in zip(vec1, vec2))
    norm1 = sum(a * a for a in vec1) ** 0.5
    norm2 = sum(b * b for b in vec2) ** 0.5
    if norm1 == 0 or norm2 == 0: return 0
    return dot / (norm1 * norm2)

class LocalVectorDB:
    def __init__(self, client):
        self.client = client
        self.cache_path = BASE_DIR / "database" / "embeddings_cache.json"
        self.cache = self._load()

    def _load(self):
        if self.cache_path.exists():
            try:
                with open(self.cache_path, "r", encoding="utf-8") as f:
                    return json.load(f)
            except:
                pass
        return {}

    def _save(self):
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.cache_path, "w", encoding="utf-8") as f:
            json.dump(self.cache, f)

    async def embed(self, text):
        if text in self.cache:
            return self.cache[text]
        for attempt in range(3):
            try:
                # Use text-embedding-004 to create the vector
                resp = self.client.models.embed_content(model="text-embedding-004", contents=text)
                emb = resp.embeddings[0].values
                self.cache[text] = emb
                self._save()
                return emb
            except Exception as e:
                await asyncio.sleep(2)
        return None

    async def retrieve_relevant(self, query, documents, top_k=12):
        query_emb = await self.embed(query)
        if not query_emb: return documents[:top_k]
        
        scored = []
        for doc in documents:
            doc_emb = await self.embed(doc)
            if doc_emb:
                score = cosine_similarity(query_emb, doc_emb)
                scored.append((score, doc))
                
        scored.sort(key=lambda x: x[0], reverse=True)
        return [doc for score, doc in scored[:top_k]]

async def tailor_with_gemini(resume, job_title, company, jd):
    vdb = LocalVectorDB(client)
    
    # 1. Extract all experience bullets to embed
    all_bullets = []
    for exp in resume.get("experience", []):
        all_bullets.extend(exp.get("bullets", []))
        
    # 2. Retrieve top relevant bullets based on Job Description
    relevant_bullets = await vdb.retrieve_relevant(f"{job_title} at {company}\n{jd[:2000]}", all_bullets, top_k=12)
    
    # 3. Rebuild a lightweight distilled resume for the LLM prompt
    distilled_resume = resume.copy()
    distilled_experience = []
    for exp in resume.get("experience", []):
        new_exp = exp.copy()
        filtered = [b for b in exp.get("bullets", []) if b in relevant_bullets]
        if filtered:
            new_exp["bullets"] = filtered
            distilled_experience.append(new_exp)
            
    distilled_resume["experience"] = distilled_experience

    prompt = f"""You are an expert resume writer. Tailor the resume below for this job.
JOB: {job_title} at {company}
JD: {jd[:3000]}
DISTILLED RELEVANT RESUME (Filtered via Vector DB):
{json.dumps(distilled_resume, indent=2)}

Return ONLY a valid JSON object with these keys:
- summary: rewritten summary (2-3 sentences, match JD keywords)
- experience: same structure as input but bullets rewritten to highlight relevant skills
- skills: reordered to match JD
- cover_letter: 3-paragraph cover letter (plain text)
Return ONLY JSON, no markdown."""

    models_to_try = ["gemini-2.0-flash", "gemini-1.5-pro", "gemini-1.5-flash"]
    
    for attempt, model_name in enumerate(models_to_try):
        try:
            # Exponential Backoff for Rate Limiting
            for backoff_attempt in range(4):
                try:
                    response = client.models.generate_content(
                        model=model_name, 
                        contents=prompt
                    )
                    break
                except Exception as e:
                    if "429" in str(e) or "Resource Exhausted" in str(e):
                        if backoff_attempt < 3:
                            delay = (2 ** backoff_attempt) * 2 # 2s, 4s, 8s
                            print(f"[Rate Limited] {model_name}. Retrying in {delay}s...")
                            await asyncio.sleep(delay)
                            continue
                    raise e # Reraise if not 429 or retries exhausted
                    
            raw = response.text.strip()
            if raw.startswith("```"):
                raw = raw.split("```")[1]
                if raw.startswith("json"):
                    raw = raw[4:]
                raw = raw.strip()
            return json.loads(raw)
            
        except Exception as e:
            print(f"[Model Fallback] {model_name} failed: {e}")
            if attempt == len(models_to_try) - 1:
                print("All fallback models exhausted. Using default master resume.")
                return resume # Fallback to original resume if API is down

def generate_pdf(resume, tailored, company, job_title):
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.lib import colors
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, HRFlowable

    safe_name = f"{company}_{job_title}".replace(" ", "_").replace("/", "-")[:50]
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    
    # Ensure generated directory exists
    output_dir = BASE_DIR / "resume" / "generated"
    output_dir.mkdir(parents=True, exist_ok=True)
    
    output_path = output_dir / f"{safe_name}_{timestamp}.pdf"

    doc = SimpleDocTemplate(str(output_path), pagesize=A4,
                            rightMargin=15*mm, leftMargin=15*mm,
                            topMargin=12*mm, bottomMargin=12*mm)
    styles = getSampleStyleSheet()
    name_style = ParagraphStyle("Name", parent=styles["Title"], fontSize=18, spaceAfter=2)
    contact_style = ParagraphStyle("Contact", parent=styles["Normal"], fontSize=9, spaceAfter=6, textColor=colors.grey)
    section_style = ParagraphStyle("Section", parent=styles["Heading2"], fontSize=11, spaceBefore=10, spaceAfter=3, textColor=colors.HexColor("#1a73e8"))
    body_style = ParagraphStyle("Body", parent=styles["Normal"], fontSize=9.5, spaceAfter=2)
    bullet_style = ParagraphStyle("Bullet", parent=styles["Normal"], fontSize=9, leftIndent=12, spaceAfter=1)

    basics = resume["basics"]
    story = []
    story.append(Paragraph(basics["name"], name_style))
    story.append(Paragraph(f'{basics["email"]} | {basics["phone"]} | {basics["location"]} | {basics.get("linkedin","")}', contact_style))
    story.append(HRFlowable(width="100%", thickness=0.5, color=colors.lightgrey))
    
    story.append(Paragraph("SUMMARY", section_style))
    story.append(Paragraph(tailored.get("summary", basics["summary"]), body_style))
    
    story.append(Paragraph("EXPERIENCE", section_style))
    for exp in tailored.get("experience", resume["experience"]):
        story.append(Paragraph(f'<b>{exp["title"]}</b> — {exp["company"]} | {exp["start"]} – {exp["end"]}', body_style))
        for bullet in exp.get("bullets", []):
            story.append(Paragraph(f"• {bullet}", bullet_style))
        story.append(Spacer(1, 3))
        
    story.append(Paragraph("SKILLS", section_style))
    for category, items in tailored.get("skills", resume["skills"]).items():
        if isinstance(items, list):
            story.append(Paragraph(f"<b>{category.title()}:</b> {', '.join(items)}", body_style))
            
    story.append(Paragraph("EDUCATION", section_style))
    for edu in resume["education"]:
        story.append(Paragraph(f'<b>{edu["degree"]}</b> — {edu["institution"]} ({edu["year"]})', body_style))
        
    if resume.get("projects"):
        story.append(Paragraph("PROJECTS", section_style))
        for p in resume["projects"]:
            story.append(Paragraph(f'<b>{p["name"]}</b> — {p["description"]}', body_style))
            
    doc.build(story)
    return str(output_path)

async def tailor_resume(job_title, company, job_description, generate_cover_letter=True):
    resume = load_resume()
    tailored = await tailor_with_gemini(resume, job_title, company, job_description)
    pdf_path = generate_pdf(resume, tailored, company, job_title)
    
    cover_letter = tailored.pop("cover_letter", "")
    cover_path = ""
    if generate_cover_letter and cover_letter:
        cover_path = pdf_path.replace(".pdf", "_cover.txt")
        with open(cover_path, "w") as f:
            f.write(f"Cover Letter — {job_title} at {company}\n\n{cover_letter}")
            
    return {"status": "success", "resume_pdf": pdf_path, "cover_letter": cover_path}