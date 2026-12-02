"""
ArgoCD LangChain tools for deployment management and troubleshooting.
Provides tools for interacting with ArgoCD applications and resources.
"""
import json
import re
import requests
from typing import List, Dict, Any, Optional
from langchain_core.tools import tool, BaseTool
from utilities.logger import logger
from utilities.config import Config
import yaml


def _get_argocd_config(environment: str) -> tuple[str, str]:
    """
    Get ArgoCD configuration for the specified environment.

    Args:
        environment: 'prod' or 'dev'

    Returns:
        Tuple of (base_url, api_token)
    """
    if environment.lower() == 'prod':
        base_url = getattr(Config, 'PRD_ARGOCD_BASE_URL', '')
        api_token = getattr(Config, 'PRD_ARGOCD_API_TOKEN', '')
    elif environment.lower() == 'dev':
        base_url = getattr(Config, 'DEV_ARGOCD_BASE_URL', '')
        api_token = getattr(Config, 'DEV_ARGOCD_API_TOKEN', '')
    else:
        raise ValueError(f"Invalid environment '{environment}'. Must be 'prod' or 'dev'")

    if not base_url or not api_token:
        raise ValueError(f"ArgoCD configuration not found for environment '{environment}'. "
                         f"Please set {environment.upper()}_ARGOCD_BASE_URL and {environment.upper()}_ARGOCD_API_TOKEN")

    return base_url, api_token


def _make_argocd_request(environment: str, method: str, endpoint: str, params: Optional[Dict] = None, json_data: Optional[Dict] = None) -> Dict[str, Any]:
    """
    Make a request to the ArgoCD API.

    Args:
        environment: 'prod' or 'dev'
        method: HTTP method (GET, POST, PUT, DELETE)
        endpoint: API endpoint path
        params: Query parameters
        json_data: JSON body for POST/PUT requests

    Returns:
        API response as dictionary
    """
    base_url, api_token = _get_argocd_config(environment)

    url = f"{base_url.rstrip('/')}{endpoint}"
    headers = {
        'Authorization': f'Bearer {api_token}',
        'Content-Type': 'application/json'
    }

    try:
        response = requests.request(
            method=method,
            url=url,
            headers=headers,
            params=params,
            json=json_data,
            timeout=30
        )
        response.raise_for_status()
        return response.json() if response.content else {}
    except requests.exceptions.RequestException as e:
        logger.error(f"ArgoCD API request failed for {environment}: {e}")
        raise Exception(f"ArgoCD API error: {str(e)}")


@tool
def argocd_list_clusters(environment: str) -> str:
    """
    List all ArgoCD cluster names.

    Args:
        environment: ArgoCD environment ('prod' or 'dev')

    Returns:
        JSON list of cluster names
    """
    try:
        response = _make_argocd_request(environment, 'GET', '/api/v1/clusters')

        # Extract cluster names
        cluster_names = [cluster.get('name') for cluster in response.get('items', []) if cluster.get('name')]

        # Remove "in-cluster" if present
        if 'in-cluster' in cluster_names:
            cluster_names.remove('in-cluster')

        result = {
            'environment': environment,
            'totalClusters': len(cluster_names),
            'clusters': cluster_names
        }

        return json.dumps(result, indent=2)
    except Exception as e:
        logger.error(f"Error getting ArgoCD clusters in {environment}: {e}")
        return f"Error getting clusters: {str(e)}"


@tool
def argocd_list_applications(environment: str, search: str = "", cluster: str = "", health_status: str = "", namespace: str = "", exclude_regex: str = "", limit: int = 50) -> str:
    """
    List ArgoCD applications with optional filtering. Results are limited to prevent token overflow.

    Args:
        environment: ArgoCD environment ('prod' or 'dev')
        search: Optional search term for name/project/repo (supports regex patterns)
        cluster: Optional cluster filter
        health_status: Optional health status filter (e.g., 'Healthy', 'Degraded', 'Missing', 'Unknown')
        namespace: Optional namespace filter (destination namespace)
        exclude_regex: Optional regex pattern to exclude from results (e.g., 'stg|staging' to exclude staging)
        limit: Maximum number of applications to return (default: 50, max: 100)

    Returns:
        JSON list of applications with status (limited to prevent token overflow)
    """
    try:
        # Enforce reasonable limits to prevent token overflow
        if limit > 100:
            limit = 100
        elif limit <= 0:
            limit = 50

        # Get all applications (ArgoCD API doesn't support server-side search)
        response = _make_argocd_request(environment, 'GET', '/api/v1/applications')

        # Extract key information from applications
        apps = []
        total_processed = 0
        for app in response.get('items', []):
            total_processed += 1
            destination_server = app.get('spec', {}).get('destination', {}).get('server', '')
            destination_name = app.get('spec', {}).get('destination', {}).get('name', '')

            app_info = {
                'name': app.get('metadata', {}).get('name'),
                'namespace': app.get('metadata', {}).get('namespace'),
                'project': app.get('spec', {}).get('project'),
                'repoURL': app.get('spec', {}).get('source', {}).get('repoURL'),
                'targetRevision': app.get('spec', {}).get('source', {}).get('targetRevision'),
                'path': app.get('spec', {}).get('source', {}).get('path'),
                'destinationServer': destination_server,
                'destinationName': destination_name,
                'destinationNamespace': app.get('spec', {}).get('destination', {}).get('namespace', ''),
                'syncStatus': app.get('status', {}).get('sync', {}).get('status'),
                'healthStatus': app.get('status', {}).get('health', {}).get('status')
            }

            # Apply cluster filter if provided
            cluster_match = True
            if cluster:
                cluster_lower = cluster.lower()
                cluster_match = (
                    cluster_lower in destination_server.lower() or
                    cluster_lower in destination_name.lower() or
                    destination_server == cluster or
                    destination_name == cluster
                )

            # Apply search filter if provided (supports regex)
            search_match = True
            if search:
                searchable_fields = [
                    app_info.get('name', ''),
                    app_info.get('project', ''),
                    app_info.get('repoURL', ''),
                    app_info.get('namespace', ''),
                    app_info.get('path', ''),
                    app_info.get('destinationServer', ''),
                    app_info.get('destinationName', '')
                ]

                # Try regex first, fall back to simple string search
                search_match = False
                try:
                    # Compile regex pattern (case insensitive)
                    pattern = re.compile(search, re.IGNORECASE)
                    for field in searchable_fields:
                        if field and pattern.search(str(field)):
                            search_match = True
                            break
                except re.error:
                    # If regex is invalid, fall back to simple string search
                    search_lower = search.lower()
                    search_match = any(search_lower in str(field).lower() for field in searchable_fields if field)

            # Apply health status filter if provided
            health_match = True
            if health_status:
                app_health = app_info.get('healthStatus', '').lower()
                health_match = health_status.lower() in app_health or app_health == health_status.lower()

            # Apply namespace filter if provided
            namespace_match = True
            if namespace:
                app_namespace = app_info.get('destinationNamespace', '').lower()
                namespace_match = namespace.lower() in app_namespace or app_namespace == namespace.lower()

            # Apply exclude regex filter if provided
            exclude_match = True
            if exclude_regex:
                excludable_fields = [
                    app_info.get('name', ''),
                    app_info.get('project', ''),
                    app_info.get('repoURL', ''),
                    app_info.get('namespace', ''),
                    app_info.get('path', ''),
                    app_info.get('destinationServer', ''),
                    app_info.get('destinationName', ''),
                    app_info.get('destinationNamespace', '')
                ]

                try:
                    # Compile regex pattern (case insensitive)
                    exclude_pattern = re.compile(exclude_regex, re.IGNORECASE)
                    for field in excludable_fields:
                        if field and exclude_pattern.search(str(field)):
                            exclude_match = False
                            break
                except re.error:
                    # If regex is invalid, fall back to simple string search
                    exclude_lower = exclude_regex.lower()
                    for field in excludable_fields:
                        if field and exclude_lower in str(field).lower():
                            exclude_match = False
                            break

            # Include app only if it matches all filters
            if cluster_match and search_match and health_match and namespace_match and exclude_match:
                apps.append(app_info)

                # Stop processing if we've reached the limit
                if len(apps) >= limit:
                    break

        result = {
            'environment': environment,
            'totalFound': len(apps),
            'totalProcessed': total_processed,
            'limitApplied': limit,
            'resultsLimited': len(apps) >= limit,
            'searchTerm': search if search else None,
            'clusterFilter': cluster if cluster else None,
            'healthStatusFilter': health_status if health_status else None,
            'namespaceFilter': namespace if namespace else None,
            'excludeRegex': exclude_regex if exclude_regex else None,
            'applications': apps
        }

        return json.dumps(result, indent=2)
    except Exception as e:
        logger.error(f"Error listing ArgoCD applications in {environment}: {e}")
        return f"Error listing applications: {str(e)}"


@tool
def argocd_get_application(environment: str, application_name: str) -> str:
    """
    Get detailed ArgoCD application info.

    Args:
        environment: ArgoCD environment ('prod' or 'dev')
        application_name: Application name

    Returns:
        JSON with application details and status
    """
    try:
        response = _make_argocd_request(environment, 'GET', f'/api/v1/applications/{application_name}')

        # Extract key application details
        app_info = {
            'name': response.get('metadata', {}).get('name'),
            'namespace': response.get('metadata', {}).get('namespace'),
            'project': response.get('spec', {}).get('project'),
            'source': {
                'repoURL': response.get('spec', {}).get('source', {}).get('repoURL'),
                'targetRevision': response.get('spec', {}).get('source', {}).get('targetRevision'),
                'path': response.get('spec', {}).get('source', {}).get('path')
            },
            'destination': {
                'server': response.get('spec', {}).get('destination', {}).get('server'),
                'namespace': response.get('spec', {}).get('destination', {}).get('namespace')
            },
            'syncPolicy': response.get('spec', {}).get('syncPolicy'),
            'status': {
                'sync': response.get('status', {}).get('sync', {}),
                'health': response.get('status', {}).get('health', {}),
                'conditions': response.get('status', {}).get('conditions', [])
            }
        }

        return json.dumps(app_info, indent=2)
    except Exception as e:
        logger.error(f"Error getting ArgoCD application {application_name} in {environment}: {e}")
        return f"Error getting application: {str(e)}"


# @tool
# def argocd_sync_application(environment: str, application_name: str) -> str:
#     """
#     Trigger ArgoCD application sync.

#     Args:
#         environment: ArgoCD environment ('prod' or 'dev')
#         application_name: Application name

#     Returns:
#         Sync operation status
#     """
#     try:
#         response = _make_argocd_request(environment, 'POST', f'/api/v1/applications/{application_name}/sync')

#         sync_result = {
#             'operation': response.get('operation'),
#             'status': response.get('status'),
#             'message': f"Sync operation initiated for application '{application_name}' in {environment}"
#         }

#         return json.dumps(sync_result, indent=2)
#     except Exception as e:
#         logger.error(f"Error syncing ArgoCD application {application_name} in {environment}: {e}")
#         return f"Error syncing application: {str(e)}"


# @tool
# def argocd_refresh_application(environment: str, application_name: str) -> str:
#     """
#     Refresh ArgoCD application from Git.

#     Args:
#         environment: ArgoCD environment ('prod' or 'dev')
#         application_name: Application name

#     Returns:
#         Refresh operation status
#     """
#     try:
#         response = _make_argocd_request(environment, 'POST', f'/api/v1/applications/{application_name}/refresh')

#         refresh_result = {
#             'application': application_name,
#             'status': 'refreshed',
#             'message': f"Refresh operation completed for application '{application_name}' in {environment}",
#             'timestamp': response.get('metadata', {}).get('creationTimestamp')
#         }

#         return json.dumps(refresh_result, indent=2)
#     except Exception as e:
#         logger.error(f"Error refreshing ArgoCD application {application_name} in {environment}: {e}")
#         return f"Error refreshing application: {str(e)}"


@tool
def argocd_get_application_resources(environment: str, application_name: str) -> str:
    """
    Get ArgoCD application resource tree.

    Args:
        environment: ArgoCD environment ('prod' or 'dev')
        application_name: Application name

    Returns:
        JSON with resource tree and status
    """
    try:
        response = _make_argocd_request(environment, 'GET', f'/api/v1/applications/{application_name}/resource-tree')

        # Extract resource information
        resources = []
        for resource in response.get('nodes', []):
            resources.append({
                'kind': resource.get('kind'),
                'name': resource.get('name'),
                'namespace': resource.get('namespace'),
                'version': resource.get('version'),
                'group': resource.get('group'),
                'health': resource.get('health'),
                'status': resource.get('status'),
                'createdAt': resource.get('createdAt'),
                'uid': resource.get('uid')
            })

        return json.dumps({
            'application': application_name,
            'resources': resources,
            'resourceCount': len(resources)
        }, indent=2)
    except Exception as e:
        logger.error(f"Error getting ArgoCD application resources for {application_name} in {environment}: {e}")
        return f"Error getting application resources: {str(e)}"


@tool
def argocd_get_application_manifest(environment: str, application_name: str) -> str:
    """
    Get ArgoCD Application manifest YAML.

    Args:
        environment: ArgoCD environment ('prod' or 'dev')
        application_name: Application name

    Returns:
        YAML manifest of Application resource
    """
    try:
        response = _make_argocd_request(environment, 'GET', f'/api/v1/applications/{application_name}')

        # Build the Application manifest structure
        app_manifest = {
            'apiVersion': 'argoproj.io/v1alpha1',
            'kind': 'Application',
            'metadata': {
                'name': response.get('metadata', {}).get('name'),
                'namespace': response.get('metadata', {}).get('namespace', 'argocd'),
                'labels': response.get('metadata', {}).get('labels', {}),
                'annotations': response.get('metadata', {}).get('annotations', {})
            },
            'spec': response.get('spec', {})
        }

        # Clean up empty fields
        if not app_manifest['metadata']['labels']:
            del app_manifest['metadata']['labels']
        if not app_manifest['metadata']['annotations']:
            del app_manifest['metadata']['annotations']

        # Convert to YAML
        yaml_manifest = yaml.dump(app_manifest, default_flow_style=False, sort_keys=False)

        return f"# ArgoCD Application manifest for: {application_name} ({environment})\n\n{yaml_manifest}"

    except Exception as e:
        logger.error(f"Error getting ArgoCD application manifest for {application_name} in {environment}: {e}")
        return f"Error getting application manifest: {str(e)}"


@tool
def argocd_get_application_events(environment: str, application_name: str) -> str:
    """
    Get ArgoCD application events for troubleshooting.

    Args:
        environment: ArgoCD environment ('prod' or 'dev')
        application_name: Application name

    Returns:
        JSON with recent events
    """
    try:
        response = _make_argocd_request(environment, 'GET', f'/api/v1/applications/{application_name}/events')

        events = []
        items = response.get('items', [])
        if not items:
            items = []

        for event in items:
            events.append({
                'reason': event.get('reason'),
                'message': event.get('message'),
                'type': event.get('type'),
                'firstTimestamp': event.get('firstTimestamp'),
                'lastTimestamp': event.get('lastTimestamp'),
                'count': event.get('count'),
                'source': event.get('source', {}).get('component'),
                'involvedObject': {
                    'kind': event.get('involvedObject', {}).get('kind'),
                    'name': event.get('involvedObject', {}).get('name'),
                    'namespace': event.get('involvedObject', {}).get('namespace')
                }
            })

        return json.dumps({
            'application': application_name,
            'events': events,
            'eventCount': len(events)
        }, indent=2)
    except Exception as e:
        logger.error(f"Error getting ArgoCD application events for {application_name} in {environment}: {e}")
        return f"Error getting application events: {str(e)}"


@tool
def argocd_get_pod_logs(environment: str, application_name: str, pod_name: str = "", container_name: str = "", namespace: str = "", tail_lines: int = 100, since_seconds: int = 0) -> str:
    """
    Get pod logs from ArgoCD application using the PodLogs2 API.

    Args:
        environment: ArgoCD environment ('prod' or 'dev')
        application_name: Application name
        pod_name: Name of the specific pod
        container_name: Specific container name (optional)
        namespace: Kubernetes namespace (optional)
        tail_lines: Number of recent log lines (default: 100)
        since_seconds: Get logs since X seconds ago (default: 0)

    Returns:
        Pod logs
    """
    try:
        base_url, api_token = _get_argocd_config(environment)

        if not pod_name:
            return "Error: pod_name is required for logs API"

        # Based on Swagger UI: ApplicationService_PodLogs2
        # Correct endpoint: /api/v1/applications/{application_name}/pods/{pod_name}/logs
        url = f"{base_url.rstrip('/')}/api/v1/applications/{application_name}/pods/{pod_name}/logs"

        params = {}
        if tail_lines > 0:
            params['tailLines'] = tail_lines
        if since_seconds > 0:
            params['sinceSeconds'] = since_seconds
        if container_name:
            params['container'] = container_name
        if namespace:
            params['namespace'] = namespace

        headers = {
            'Authorization': f'Bearer {api_token}',
            'Accept': 'text/plain'
        }

        response = requests.get(url, headers=headers, params=params, timeout=30)
        response.raise_for_status()

        if response.text:
            return response.text
        else:
            return f"No logs available for pod '{pod_name}' (empty response - pod may not be running or have no output)"

    except Exception as e:
        logger.error(f"Error getting ArgoCD pod logs for {application_name} in {environment}: {e}")
        return f"Error getting pod logs: {str(e)}"


def get_all_argocd_tools() -> List[BaseTool]:
    """Returns a list of all ArgoCD tools."""
    return [
        argocd_list_clusters,
        argocd_list_applications,
        argocd_get_application,
        # argocd_sync_application,
        # argocd_refresh_application,
        argocd_get_application_resources,
        argocd_get_application_manifest,
        argocd_get_application_events,
        argocd_get_pod_logs
    ]
