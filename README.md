# Job Recruitment Management & Analytics System

## Project Overview

The **Job Recruitment Management & Analytics System** is a web-based application developed to simplify and manage the recruitment process. It helps administrators manage job postings, candidate information, applications, interviews, and recruitment analytics through a centralized platform.

The system also provides a public career portal where candidates can explore available job opportunities and apply online. An AI-powered assistant helps users with recruitment-related queries.

## Key Features

### 1. Admin Login
- Secure admin authentication.
- Protected access to recruitment management modules.
- Admin logout functionality.

### 2. Job Management
- Add, update, view, and delete job postings.
- Manage job descriptions, departments, and closing dates.
- Track job status such as Open and Closed.

### 3. Candidate Management
- Add and manage candidate information.
- Upload, view, and download resumes.
- Maintain candidate details and preferred roles.

### 4. Application Management
- Receive applications through the public career portal.
- Maintain candidate application records.
- Track application statuses.

### 5. Interview Management
- Schedule candidate interviews.
- Manage interview rounds and interview modes.
- Update interview results and feedback.

### 6. Recruitment Analytics
- View recruitment statistics.
- Analyze job-wise applications.
- Visualize application statuses and interview results using charts.

### 7. Reports and Excel Export
- Generate recruitment reports.
- Export candidate information to Excel.

### 8. AI Recruitment Assistant
- Local AI chatbot powered by Ollama.
- Helps users with recruitment-related questions.
- Provides recruitment information without requiring a paid AI API.

### 9. Public Career Portal
- Browse available job opportunities.
- View job details.
- Apply for jobs online without admin login.

## Technologies Used

| Category | Technologies |
|---|---|
| Frontend | HTML, CSS |
| Backend | Python, Flask |
| Database | MySQL |
| Data Analysis | Pandas, NumPy |
| Data Visualization | Matplotlib |
| Excel Reports | OpenPyXL |
| AI Assistant | Ollama, Llama 3.2 |
| Development Tools | VS Code, Git, GitHub |

## Project Structure

```text
Job_Recruitment_Management_Analytics/
│
├── app.py
├── config.py
├── requirements.txt
├── README.md
│
├── templates/
│   ├── base.html
│   ├── login.html
│   ├── dashboard.html
│   ├── jobs.html
│   ├── candidates.html
│   ├── applications.html
│   ├── interviews.html
│   ├── analytics.html
│   ├── reports.html
│   ├── careers.html
│   └── ...
│
├── static/
│   ├── css/
│   ├── js/
│   └── charts/
│
├── candidate_resumes/
│
└── reports/
```

*The structure above is illustrative; adjust it to match the actual project folders.*

## Installation and Setup

### Prerequisites

- Python 3
- MySQL Community Server
- Visual Studio Code
- Ollama (for the AI assistant)

### Step 1: Clone the Repository

```bash
git clone https://github.com/tejaswane09/Job-Recruitment-Management-Analytics-Systems.git
```

### Step 2: Navigate to the Project Folder

```bash
cd Job-Recruitment-Management-Analytics-Systems
```

### Step 3: Create a Virtual Environment

```bash
python3 -m venv venv
```

Activate it:

```bash
source venv/bin/activate
```

### Step 4: Install Dependencies

```bash
pip install -r requirements.txt
```

### Step 5: Configure MySQL

1. Start MySQL Server.
2. Create the database:

```sql
CREATE DATABASE recruitment_db;
```

3. Configure your database connection details in the project's environment configuration.
4. Set the required admin credentials and Flask secret key securely.

### Step 6: Configure the AI Assistant

Install Ollama and download the model:

```bash
ollama pull llama3.2:3b
```

Ensure Ollama is running before using the AI assistant.

### Step 7: Run the Application

```bash
python app.py
```

Open your browser and visit:

```text
http://127.0.0.1:5000/
```

## Application Modules

- Admin Dashboard
- Job Management
- Candidate Management
- Application Management
- Interview Management
- Recruitment Analytics
- Excel Reports
- AI Recruitment Assistant
- Public Career Portal

## Project Objective

The main objective of this project is to develop an efficient recruitment management platform that reduces manual recruitment work, organizes candidate information, simplifies application tracking, and provides useful insights through data analytics and AI assistance.

## Future Enhancements

- Candidate registration and secure profile management.
- AI-based resume screening.
- Candidate-job matching using machine learning.
- Automated interview scheduling.
- Advanced recruitment prediction and analytics.

## Author

**Tejaswini**  
B.Tech – Information Technology

## License

This project is developed for academic and educational purposes.