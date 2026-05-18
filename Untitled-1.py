#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""
Threads RSS 요약 및 이메일 리포트 자동화 스크립트 (Layer 3: Execution)
- Gmail API (OAuth2) 연동 버전
- RSS 피드 수집 및 24시간 이내 필터링
- Gemini API를 통한 구조화된 JSON 데이터 획득
- Python 내부의 프리미엄 일관성 HTML 템플릿 엔진을 활용한 이메일 렌더링
- Gmail API를 이용한 이메일 리포트 발송
"""

import os
import sys
import time
import datetime
import base64
import json
import re
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

# 외부 패키지 임포트 예외 처리
try:
    import feedparser
    import dotenv
    import google.generativeai as genai
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow
    from googleapiclient.discovery import build
except ImportError as e:
    print(f"[Error] 필수 라이브러리가 설치되어 있지 않습니다. {e}")
    print("설치 명령: pip install feedparser google-generativeai python-dotenv google-api-python-client google-auth-httplib2 google-auth-oauthlib")
    sys.exit(1)

# .env 파일 로드
dotenv.load_dotenv()

# 구글 API 권한 범위 (이메일 전송에 최소 필요한 권한만 사용)
SCOPES = ['https://www.googleapis.com/auth/gmail.send']

# 파일 경로 정의
CREDENTIALS_FILE = 'credentials.json'
TOKEN_FILE = 'token.json'


def get_gmail_service():
    """구글 OAuth2 인증을 거쳐 Gmail API 서비스 객체 획득"""
    creds = None
    # 이전에 발급받은 토큰이 있다면 로드
    if os.path.exists(TOKEN_FILE):
        creds = Credentials.from_authorized_user_file(TOKEN_FILE, SCOPES)
        
    # 토큰이 없거나 만료된 경우 재인증
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            print("[Info] 만료된 OAuth 토큰을 새로 고칩니다...")
            try:
                creds.refresh(Request())
            except Exception as e:
                print(f"[Warning] 토큰 갱신 실패. 새로 로그인을 시도합니다: {e}")
                creds = None
                
        if not creds:
            if not os.path.exists(CREDENTIALS_FILE):
                print(f"[Error] OAuth 설정을 위한 '{CREDENTIALS_FILE}' 파일이 존재하지 않습니다.")
                print("구글 클라우드 콘솔에서 데스크톱 앱용 OAuth 클라이언트 ID를 만들어 credentials.json 파일로 다운로드해 주세요.")
                return None
            
            print("[Info] 브라우저를 열어 구글 계정 로그인을 진행합니다...")
            flow = InstalledAppFlow.from_client_secrets_file(CREDENTIALS_FILE, SCOPES)
            creds = flow.run_local_server(port=8080)
            
        # 신규 토큰 저장
        with open(TOKEN_FILE, 'w') as token:
            token.write(creds.to_json())
            print(f"[Success] OAuth 토큰이 {TOKEN_FILE} 파일에 저장되었습니다.")
            
    return build('gmail', 'v1', credentials=creds)


def fetch_rss_feed(feed_url):
    """RSS 피드 데이터 수집 및 파싱"""
    print(f"[Info] RSS 수집을 시작합니다: {feed_url}")
    try:
        feed = feedparser.parse(feed_url)
        if hasattr(feed, 'bozo') and feed.bozo:
            print(f"[Warning] RSS XML 파싱 중 약한 오류 발생 (계속 진행): {feed.bozo_exception}")
        if len(feed.entries) > 0:
            print(f"[Success] RSS 피드를 성공적으로 가져왔습니다. ({len(feed.entries)}개 항목)")
            return feed
        else:
            print("[Warning] 피드에 항목이 비어있습니다.")
            return feed
    except Exception as e:
        print(f"[Error] RSS 가져오기 실패: {e}")
        return None


def filter_recent_entries(feed, hours=24):
    """최근 N시간 이내에 작성된 게시물만 필터링"""
    if not feed or not feed.entries:
        return []

    recent_entries = []
    now = datetime.datetime.now(datetime.timezone.utc)
    time_limit = now - datetime.timedelta(hours=hours)

    print(f"[Info] {hours}시간 이내에 게시된 글을 필터링합니다. (기준시각: UTC {now.strftime('%Y-%m-%d %H:%M:%S')})")

    for entry in feed.entries:
        # 발행 시간 정보 추출
        published_parsed = getattr(entry, "published_parsed", None)
        if not published_parsed:
            print(f"[Warning] 발행 시간 정보가 없는 게시물을 스킵합니다: {entry.title}")
            continue

        # struct_time -> UTC datetime 변환
        entry_time = datetime.datetime(*published_parsed[:6], tzinfo=datetime.timezone.utc)
        
        # 시간 비교
        if entry_time >= time_limit:
            recent_entries.append({
                "title": entry.get("title", "제목 없음"),
                "link": entry.get("link", "#"),
                "description": entry.get("description", "본문 없음"),
                "published": entry_time.strftime("%Y-%m-%d %H:%M:%S")
            })
            print(f" -> [선택] {entry.get('title')[:25]}... (발행시각: UTC {entry_time})")
        else:
            # 출력 가독성을 위해 제외 로그 생략 가능하나 디버깅용으로 남김
            pass

    print(f"[Success] 필터링 완료: 총 {len(recent_entries)}개 게시물 선택됨.")
    return recent_entries


def render_html_newsletter(data, has_entries=True):
    """구조화된 데이터를 받아 프리미엄 반응형 HTML 뉴스레터로 렌더링"""
    
    # 24시간 내 게시물이 없는 경우의 안부 템플릿 처리
    if not has_entries:
        return f"""
        <!DOCTYPE html>
        <html lang="ko">
        <head>
          <meta charset="UTF-8">
          <meta name="viewport" content="width=device-width, initial-scale=1.0">
          <title>Threads Daily Report</title>
        </head>
        <body style="margin: 0; padding: 0; background-color: #f8fafc; font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif;">
          <table width="100%" border="0" cellpadding="0" cellspacing="0" style="background-color: #f8fafc; padding: 40px 16px;">
            <tr>
              <td align="center">
                <table width="100%" cellspacing="0" cellpadding="0" style="max-width: 600px; background-color: #ffffff; border-radius: 16px; overflow: hidden; box-shadow: 0 10px 15px -3px rgba(0, 0, 0, 0.05); border: 1px solid #e2e8f0;">
                  <tr>
                    <td style="background: linear-gradient(135deg, #0f766e 0%, #115e59 100%); padding: 32px 24px; text-align: center;">
                      <h1 style="color: #ffffff; margin: 0; font-size: 24px; font-weight: 800; letter-spacing: -0.5px;">Threads Daily Report</h1>
                      <p style="color: #ccfbf1; margin: 8px 0 0 0; font-size: 14px; font-weight: 500;">최근 24시간 게시물 분석</p>
                    </td>
                  </tr>
                  <tr>
                    <td style="padding: 40px 24px; text-align: center;">
                      <div style="font-size: 48px; margin-bottom: 16px;">☕</div>
                      <h2 style="font-size: 20px; font-weight: 700; color: #111827; margin: 0 0 12px 0;">최근 24시간 동안 새로운 게시물이 없습니다.</h2>
                      <p style="font-size: 15px; color: #4b5563; line-height: 1.6; margin: 0 0 24px 0;">
                        choi 님이 지난 24시간 동안 Threads에 새로 게시한 글이 없습니다.<br>
                        더 알찬 소식들이 쌓이는 동안 여유롭고 생산적인 하루 보내시기를 에이전트가 진심으로 응원합니다!
                      </p>
                      <div style="height: 1px; background-color: #e2e8f0; margin-bottom: 24px;"></div>
                      <p style="font-size: 14px; color: #0f766e; font-weight: 600; font-style: italic; margin: 0;">"No news is good news. 좋은 하루 보내세요!"</p>
                    </td>
                  </tr>
                  <tr>
                    <td style="background-color: #f1f5f9; padding: 24px; text-align: center; border-top: 1px solid #e2e8f0;">
                      <p style="margin: 0; font-size: 12px; color: #64748b;">본 메일은 Threads RSS 요약 & Gmail 자동화 파이프라인에 의해 발송되었습니다.</p>
                      <p style="margin: 4px 0 0 0; font-size: 12px; color: #94a3b8;">© 2026 Threads Agent. All rights reserved.</p>
                    </td>
                  </tr>
                </table>
              </td>
            </tr>
          </table>
        </body>
        </html>
        """

    theme_summary = data.get("theme_summary", "오늘의 테마 분석 완료")
    posts = data.get("posts", [])
    actionable_insights = data.get("actionable_insights", [])
    agent_comment = data.get("agent_comment", "생산적인 하루 보내세요!")

    # 1. 개별 포스트 HTML 생성 (일관성 있는 카드 레이아웃 및 고대비 버튼)
    posts_html = ""
    for post in posts:
        index = post.get("index", "?")
        title = post.get("title", "제목 없음")
        summary = post.get("summary", "내용 요약 없음")
        link = post.get("link", "#")

        posts_html += f"""
        <table width="100%" cellspacing="0" cellpadding="0" style="background-color: #ffffff; border-radius: 12px; border: 1px solid #e2e8f0; margin-bottom: 16px; overflow: hidden; box-shadow: 0 4px 6px -1px rgba(0, 0, 0, 0.03);">
          <tr>
            <td style="padding: 20px;">
              <h3 style="font-size: 16px; font-weight: 700; color: #0f766e; margin: 0 0 10px 0; line-height: 1.4;">
                [{index}] {title}
              </h3>
              <p style="font-size: 14.5px; color: #334155; margin: 0 0 16px 0; line-height: 1.6;">
                {summary}
              </p>
              <a href="{link}" target="_blank" style="display: inline-block; background-color: #0f766e; color: #ffffff; font-size: 13px; font-weight: 700; text-decoration: none; padding: 9px 18px; border-radius: 6px; box-shadow: 0 2px 4px rgba(15, 118, 110, 0.15);">
                원본 링크 확인 →
              </a>
            </td>
          </tr>
        </table>
        """

    # 2. 비즈니스 적용점 HTML 생성 (일관성 있는 넘버링 아이콘 테크닉)
    insights_html = ""
    for idx, insight in enumerate(actionable_insights, 1):
        title = insight.get("title", "적용점")
        desc = insight.get("description", "설명 없음")
        
        insights_html += f"""
        <table width="100%" cellspacing="0" cellpadding="0" style="margin-bottom: 20px;">
          <tr>
            <td valign="top" style="width: 36px;">
              <div style="background-color: #ccfbf1; color: #0f766e; font-size: 13px; font-weight: 800; width: 24px; height: 24px; line-height: 24px; text-align: center; border-radius: 12px;">
                {idx}
              </div>
            </td>
            <td valign="top" style="padding-left: 8px;">
              <h4 style="font-size: 15px; font-weight: 700; color: #111827; margin: 0 0 6px 0; line-height: 1.4;">
                {title}
              </h4>
              <p style="font-size: 14px; color: #4b5563; margin: 0; line-height: 1.6;">
                {desc}
              </p>
            </td>
          </tr>
        </table>
        """

    # 3. 메인 프리미엄 반응형 HTML 뉴스레터 골격에 융합
    html_newsletter = f"""
    <!DOCTYPE html>
    <html lang="ko">
    <head>
      <meta charset="UTF-8">
      <meta name="viewport" content="width=device-width, initial-scale=1.0">
      <title>Threads Daily Summary Report</title>
    </head>
    <body style="margin: 0; padding: 0; background-color: #f8fafc; font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; color: #1e293b; -webkit-font-smoothing: antialiased;">
      <table width="100%" border="0" cellpadding="0" cellspacing="0" style="background-color: #f8fafc; padding: 32px 16px;">
        <tr>
          <td align="center">
            <!-- Main Card Container -->
            <table width="100%" cellspacing="0" cellpadding="0" style="max-width: 600px; background-color: #ffffff; border-radius: 16px; overflow: hidden; box-shadow: 0 10px 15px -3px rgba(0, 0, 0, 0.05), 0 4px 6px -4px rgba(0, 0, 0, 0.05); border: 1px solid #e2e8f0;">
              
              <!-- Gradient Header -->
              <tr>
                <td style="background: linear-gradient(135deg, #0f766e 0%, #115e59 100%); padding: 36px 24px; text-align: center;">
                  <h1 style="color: #ffffff; margin: 0; font-size: 26px; font-weight: 800; letter-spacing: -0.5px; line-height: 1.3;">Threads Daily Report</h1>
                  <p style="color: #ccfbf1; margin: 8px 0 0 0; font-size: 14.5px; font-weight: 500;">choi 님의 최신 24시간 게시물 요약 & 인사이트</p>
                </td>
              </tr>
              
              <!-- Inner Body Padding -->
              <tr>
                <td style="padding: 32px 24px;">
                  
                  <!-- Today's Core Theme Accent Box -->
                  <table width="100%" cellspacing="0" cellpadding="0" style="background-color: #f0fdf4; border-left: 4px solid #10b981; border-radius: 4px 8px 8px 4px; margin-bottom: 32px;">
                    <tr>
                      <td style="padding: 16px 20px;">
                        <div style="font-size: 11.5px; font-weight: 800; color: #047857; text-transform: uppercase; letter-spacing: 0.8px; margin-bottom: 6px;">오늘의 핵심 테마</div>
                        <div style="font-size: 15.5px; font-weight: 700; color: #064e3b; line-height: 1.5;">{theme_summary}</div>
                      </td>
                    </tr>
                  </table>
                  
                  <!-- Section 1: Individual Posts -->
                  <h2 style="font-size: 18px; font-weight: 800; color: #111827; margin: 0 0 20px 0; border-bottom: 2px solid #f1f5f9; padding-bottom: 10px;">
                    <span style="color: #0f766e; margin-right: 8px;">📌</span> 개별 포스트 분석 & 요약
                  </h2>
                  
                  {posts_html}
                  
                  <!-- Section Spacer -->
                  <div style="height: 24px;"></div>
                  
                  <!-- Section 2: Actionable Insights -->
                  <h2 style="font-size: 18px; font-weight: 800; color: #111827; margin: 0 0 20px 0; border-bottom: 2px solid #f1f5f9; padding-bottom: 10px;">
                    <span style="color: #0f766e; margin-right: 8px;">💡</span> 비즈니스 & 실무 적용점 (Actionable Insights)
                  </h2>
                  
                  <table width="100%" cellspacing="0" cellpadding="0" style="background-color: #f8fafc; border-radius: 12px; border: 1px solid #e2e8f0; margin-bottom: 32px;">
                    <tr>
                      <td style="padding: 24px 20px 8px 20px;">
                        {insights_html}
                      </td>
                    </tr>
                  </table>
                  
                  <!-- Section 3: Agent Comment -->
                  <h2 style="font-size: 18px; font-weight: 800; color: #111827; margin: 0 0 20px 0; border-bottom: 2px solid #f1f5f9; padding-bottom: 10px;">
                    <span style="color: #0f766e; margin-right: 8px;">🤖</span> 비서의 에이전트 코멘트
                  </h2>
                  
                  <table width="100%" cellspacing="0" cellpadding="0" style="background-color: #f8fafc; border-radius: 12px; border: 1px dashed #cbd5e1;">
                    <tr>
                      <td style="padding: 20px; font-size: 14.5px; color: #334155; line-height: 1.65; font-style: italic;">
                        {agent_comment}
                      </td>
                    </tr>
                  </table>
                  
                </td>
              </tr>
              
              <!-- Clean Footer -->
              <tr>
                <td style="background-color: #f1f5f9; padding: 24px; text-align: center; border-top: 1px solid #e2e8f0;">
                  <p style="margin: 0; font-size: 12px; color: #64748b; line-height: 1.5;">본 메일은 Threads RSS 요약 & Gmail 자동화 파이프라인에 의해 발송되었습니다.</p>
                  <p style="margin: 4px 0 0 0; font-size: 12px; color: #94a3b8;">© 2026 Threads Agent. All rights reserved.</p>
                </td>
              </tr>
              
            </table>
          </td>
        </tr>
      </table>
    </body>
    </html>
    """
    return html_newsletter


def generate_gemini_summary(entries, api_key):
    """Gemini API를 활용한 요약 및 실행 적용점 도출 (Structured JSON + HTML Template)"""
    if not api_key:
        print("[Error] GEMINI_API_KEY 환경변수가 설정되어 있지 않습니다.")
        return None

    # API 초기화 및 모델 로드
    genai.configure(api_key=api_key)
    
    # 24시간 내 게시물이 없는 경우
    if not entries:
        print("[Info] 24시간 내 새 게시물이 없으므로 안부 리포트 HTML을 생성합니다.")
        return render_html_newsletter(None, has_entries=False)

    # 게시물 내용을 구조화된 텍스트 형식으로 가공
    content_text = ""
    for i, entry in enumerate(entries, 1):
        content_text += f"[{i}] 제목: {entry['title']}\n"
        content_text += f"링크: {entry['link']}\n"
        content_text += f"시간: {entry['published']}\n"
        content_text += f"본문 내용:\n{entry['description']}\n"
        content_text += "="*40 + "\n\n"

    prompt = f"""
    너는 Threads 서비스의 트렌드를 전문적으로 요약하고 실행 가능한 인사이트를 도출하는 고급 리서치 비서다.
    다음은 쓰레드에서 최근 24시간 동안 작성된 포스트 데이터다.
    
    {content_text}
    
    위 게시물을 면밀히 분석하여 아래 명시된 JSON 형식으로 요약 보고서를 작성해 줘.
    너의 응답은 반드시 유효한 JSON 형식이어야 하며, 다른 어떠한 설명이나 마크다운 코드 블록도 포함하지 말아야 한다.
    
    **반환할 JSON 구조**:
    {{
      "theme_summary": "전체 글을 관통하는 오늘의 핵심 테마 1줄 요약",
      "posts": [
        {{
          "index": 1,
          "title": "게시물의 핵심 주제를 매끄럽고 명확하게 살린 흥미로운 한글 제목 (원제목이 투박하거나 지저분하면 자연스럽게 다듬을 것)",
          "summary": "해당 포스트의 핵심 메시지 및 상세 내용 요약 (2~3문장)",
          "link": "이 포스트에 연결된 원래 링크 주소"
        }}
      ],
      "actionable_insights": [
        {{
          "title": "실무/일상 적용을 위한 구체적인 아이디어 제목",
          "description": "글에서 읽어낼 수 있는 생각이나 방식을 실생활, 업무, 비즈니스에 어떻게 적용할 수 있을지 구체적인 뼈대 및 실행 방안 설명"
        }}
      ],
      "agent_comment": "오늘의 트렌드에 대한 따뜻하고 전문적인 종합 소견 코멘트"
    }}
    
    **작성 조건**:
    - `posts`의 `link` 필드는 제공된 데이터의 원래 링크 주소와 100% 일치해야 한다.
    - `actionable_insights`는 반드시 **3가지 이상**을 제공해야 한다.
    - 마크다운 코드 블록(예: ```json ... ```)을 붙이지 말고 순수한 JSON 텍스트만 리턴해 줘.
    """

    print("[Info] Gemini API를 호출하여 구조화된 요약 데이터를 생성 중입니다...")
    try:
        # 안정성을 위해 JSON Mode 설정
        model = genai.GenerativeModel('gemini-2.5-flash')
        response = model.generate_content(
            prompt,
            generation_config={"response_mime_type": "application/json"}
        )
        
        raw_json = response.text.strip()
        
        # 마크다운 래퍼가 씌워져 있는 경우 정제
        if raw_json.startswith("```json"):
            raw_json = raw_json.split("```json", 1)[1]
        elif raw_json.startswith("```"):
            raw_json = raw_json.split("```", 1)[1]
        if raw_json.endswith("```"):
            raw_json = raw_json.rsplit("```", 1)[0]
            
        raw_json = raw_json.strip()
        
        # JSON 파싱 및 템플릿 렌더링
        data = json.loads(raw_json)
        print("[Success] Gemini 요약 데이터 JSON 획득 완료.")
        
        # HTML 템플릿 융합
        print("[Info] 프리미엄 HTML 뉴스레터 템플릿 렌더링을 실행합니다...")
        report_html = render_html_newsletter(data, has_entries=True)
        print("[Success] 프리미엄 요약 리포트 HTML 생성 완료.")
        return report_html

    except Exception as e:
        print(f"[Error] Gemini API 호출 또는 JSON 파싱 중 오류 발생: {e}")
        # 예외 발생 시 디버깅용 원본 텍스트 출력
        try:
            print(f"[Debug] API raw response:\n{response.text}")
        except:
            pass
        return None


def send_gmail_report(service, html_content, to_email):
    """Gmail API를 사용하여 이메일 발송"""
    print(f"[Info] Gmail API를 통한 메일 전송 시작... (수신: {to_email})")
    
    # 이메일 주소 유효성 보정 (혹시 .gmail.com으로 입력된 경우 처리)
    if "gmail.com" in to_email and "@" not in to_email:
        to_email = to_email.replace(".gmail.com", "@gmail.com")

    # 메일 메시지 작성
    message = MIMEMultipart("alternative")
    message["Subject"] = "[Threads 요약 리포트] choi 님의 최근 24시간 게시물 분석 및 적용점"
    message["To"] = to_email
    
    # HTML 본문 추가
    part_html = MIMEText(html_content, "html", "utf-8")
    message.attach(part_html)

    # Base64url 인코딩
    raw_message = base64.urlsafe_b64encode(message.as_bytes()).decode("utf-8")
    send_body = {"raw": raw_message}

    try:
        sent_message = service.users().messages().send(userId="me", body=send_body).execute()
        print(f"[Success] 이메일 리포트가 성공적으로 발송되었습니다! (메시지 ID: {sent_message['id']})")
        return True
    except Exception as e:
        print(f"[Error] Gmail 전송 실패: {e}")
        return False


def main():
    print("="*60)
    print("  [Threads RSS 요약 & Gmail 자동화 파이프라인 작동]")
    print("="*60)

    # 1. 환경 변수 체크 및 로드
    gemini_key = os.getenv("GEMINI_API_KEY")
    feed_url = os.getenv("RSS_FEED_URL")
    receiver_email = os.getenv("RECEIVER_EMAIL")

    if not gemini_key or not feed_url or not receiver_email:
        print("[Error] .env 파일에 필요한 설정 중 누락된 항목이 있습니다.")
        print("필수 변수: GEMINI_API_KEY, RSS_FEED_URL, RECEIVER_EMAIL")
        sys.exit(1)

    # 2. Gmail 서비스 인증 획득
    gmail_service = get_gmail_service()
    if not gmail_service:
        print("[Error] 구글 API 서비스 인증 획득 실패. 중단합니다.")
        sys.exit(1)

    # 3. RSS 데이터 수집
    feed = fetch_rss_feed(feed_url)
    if not feed:
        print("[Error] RSS 데이터를 수집하지 못해 파이프라인이 조기 종료됩니다.")
        sys.exit(1)

    # 4. 최근 24시간 이내 포스트 필터링
    recent_entries = filter_recent_entries(feed, hours=24)

    # 5. Gemini 요약 리포트 HTML 생성
    html_report = generate_gemini_summary(recent_entries, gemini_key)
    if not html_report:
        print("[Error] 요약 리포트 HTML 생성에 실패하여 메일을 전송할 수 없습니다.")
        sys.exit(1)

    # 6. 이메일 리포트 발송
    success = send_gmail_report(gmail_service, html_report, receiver_email)
    if success:
        print("[Success] 모든 파이프라인 단계가 정상 완료되었습니다.")
        sys.exit(0)
    else:
        print("[Error] 파이프라인 최종 발송 실패.")
        sys.exit(1)


if __name__ == "__main__":
    main()
