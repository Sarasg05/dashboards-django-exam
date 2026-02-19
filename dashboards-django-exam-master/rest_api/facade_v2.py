from datetime import datetime
from django.db.models import Q
from django.http import JsonResponse
from django.utils.timezone import now
from django.views.decorators.csrf import csrf_exempt
from .models import Dashboard, Question, Answer, CustomUser, UserSession
import bcrypt, json, secrets

SESSION_TOKEN_HEADER='Session-Token'

def dashboards(request):
    if request.method != 'GET':
        return JsonResponse({'error':'Unsupported HTTP method'}, status=405)
    response = []
    for dashboard in Dashboard.objects.all():
        json = {'id': dashboard.id, 'title': dashboard.title, 'description': dashboard.description, 'last_updated':dashboard.last_updated.isoformat() }
        response.append(json)
    return JsonResponse(response, safe=False, status=200)

def dashboard_by_id(request, id):
    if request.method != 'GET':
        return JsonResponse({'error':'Unsupported HTTP method'}, status=405)

    search = request.GET.get('search', None)

    dashboard = Dashboard.objects.get(id=id)

    db_query = Question.objects.filter(dashboard=dashboard)
    if search is not None:
        db_query = db_query.filter(Q(title__icontains=search) | Q(description__icontains=search))
    db_query = db_query.order_by('-created_datetime')

    questions_response = []
    for question in db_query:
        json = {'question_id': question.id, 'title': question.title, 'description': question.description, 'author': question.author.username, 'created_at': question.created_datetime.isoformat() }
        questions_response.append(json)
    response = {'title': dashboard.title, 'description': dashboard.description, 'last_updated': dashboard.last_updated.isoformat(), 'questions': questions_response }
    return JsonResponse(response, status=200)

def question_by_id(request, question_id):
    if request.method != 'GET':
        return JsonResponse({'error':'Unsupported HTTP method'}, status=405)

    search = request.GET.get('search', None)

    question = Question.objects.get(id=question_id)

    db_query = Answer.objects.filter(question=question)
    if search is not None:
        db_query = db_query.filter(description__icontains=search)
    db_query = db_query.order_by('-created_datetime')

    answers_response = []
    for answer in db_query:
        json = {'answer_id': answer.id, 'description': answer.description, 'author': answer.author.username, 'created_at': answer.created_datetime.isoformat() }
        answers_response.append(json)
    response = {'dashboard_title': question.dashboard.title, 'question_title': question.title, 'question_author': question.author.username, 'question': question.description, 'created_at': question.created_datetime.isoformat(), 'answers': answers_response }
    return JsonResponse(response, status=200)

@csrf_exempt
def post_new_question(request, dashboard_id):
    if request.method != 'POST':
        return JsonResponse({'error':'Unsupported HTTP method'}, status=405)

    dashboard = Dashboard.objects.get(id=dashboard_id)

    body = json.loads(request.body)
    new_question = Question()
    new_question.dashboard = dashboard
    new_title = body.get('title', None)
    if new_title == None:
        return JsonResponse({'error': 'Missing title in request body'}, status=400)
    new_description = body.get('description', None)
    if new_description == None:
        return JsonResponse({'error': 'Missing description in request body'}, status=400)
    new_question.title = new_title
    new_question.description = new_description
    logged_user = __get_logged_user(request)
    if logged_user == None:
        return JsonResponse({'error': 'Missing session-token header for authenticating the user'}, status=401)
    new_question.author = logged_user
    new_question.save()

    # Also: Update dashboard's last-updated field
    dashboard.last_updated = now()
    dashboard.save()
    return JsonResponse({'created':'True'}, status=201)

@csrf_exempt
def post_new_answer(request, question_id):
    if request.method != 'POST':
        return JsonResponse({'error':'Unsupported HTTP method'}, status=405)

    try:
        question = Question.objects.get(id=question_id)
    except Question.DoesNotExist:
        return JsonResponse({'error': 'Question not found'}, status=404)

    logged_user = __get_logged_user(request)
    if logged_user == None:
        return JsonResponse({'error': 'Missing session-token header for authenticating the user'}, status=401)

    # Solo el autor de la pregunta puede responder
    if question.author != logged_user:
        return JsonResponse({'error': 'Only the author of the question can answer'}, status=403)


    body = json.loads(request.body)
    new_answer = Answer()
    new_answer.question = question
    new_description = body.get('description', None)
    if new_description == None:
        return JsonResponse({'error': 'Missing description in request body'}, status=400)
    if new_description == "":
        return JsonResponse({'error': 'Missing description in request body'}, status=400)
    new_answer.description = new_description

    new_answer.author = logged_user
    new_answer.save()

    # Also: Update dashboard's last-updated field
    question.dashboard.last_updated = now()
    question.dashboard.save()
    return JsonResponse({'created':'True'}, status=201)

@csrf_exempt
def register(request):
    if request.method != 'POST':
        return JsonResponse({'error':'Unsupported HTTP method'}, status=405)
    body = json.loads(request.body)
    new_username = body.get('username', None)
    if new_username == None:
        return JsonResponse({'error': 'Missing username in request body'}, status=400)
    try:
        CustomUser.objects.get(username=new_username)
    except CustomUser.DoesNotExist:
        # Proceed
        new_password = body.get('password', None)
        if new_password == None:
            return JsonResponse({'error': 'Missing password in request body'}, status=400)

        encrypted_pass = bcrypt.hashpw(new_password.encode('utf8'), bcrypt.gensalt()).decode('utf8')
        new_user = CustomUser()
        new_user.username = new_username
        new_user.encrypted_password = encrypted_pass
        new_user.save()
        return JsonResponse({'created':'True'}, status=201)

    # User DOES exist.
    return JsonResponse({'error': 'User with given username already exists'}, status=409)

@csrf_exempt
def login(request):
    if request.method != 'POST':
        return JsonResponse({'error':'Unsupported HTTP method'}, status=405)
    body = json.loads(request.body)
    username = body.get('username', None)
    if username == None:
        return JsonResponse({'error': 'Missing username in request body'}, status=400)
    try:
        user = CustomUser.objects.get(username=username)
    except CustomUser.DoesNotExist:
        return JsonResponse({'error': 'Username does not exist'}, status=404)
    password = body.get('password', None)
    if password == None:
        return JsonResponse({'error': 'Missing password in request body'}, status=400)
    if bcrypt.checkpw(password.encode('utf8'), user.encrypted_password.encode('utf8')):
        new_session = UserSession()
        new_session.user = user
        new_session.token = secrets.token_hex(10)
        new_session.save()
        return JsonResponse({'created':'True', 'session_id': new_session.id, 'session_token': new_session.token }, status=201)
    else:
        return JsonResponse({'error': 'Password is invalid'}, status=401)

@csrf_exempt
def logout(request, id):
    if request.method != 'DELETE':
        return JsonResponse({'error':'Unsupported HTTP method'}, status=405)
    session = UserSession.objects.get(id=id)
    if session.token == request.headers.get(SESSION_TOKEN_HEADER, None):
        session.delete()
        return JsonResponse({'deleted':'True'}, status=200)
    else:
        return JsonResponse({'error': 'Unauthorized due to missing or invalid session-token header'}, status=401)

def __get_logged_user(request):
    session_token = request.headers.get(SESSION_TOKEN_HEADER, None)
    if session_token == None:
        return None
    try:
        session = UserSession.objects.get(token=session_token)
        return session.user
    except UserSession.DoesNotExist:
        return None
