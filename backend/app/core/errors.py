from fastapi import status


class MediaFlowError(Exception):
    code = "internal_error"
    status_code = status.HTTP_500_INTERNAL_SERVER_ERROR
    message = "Something went wrong."

    def __init__(self, message: str | None = None, *, detail: str | None = None) -> None:
        super().__init__(message or self.message)
        if message:
            self.message = message
        self.detail = detail


class EmptyUploadError(MediaFlowError):
    code = "empty_upload"
    status_code = status.HTTP_400_BAD_REQUEST
    message = "The uploaded file is empty."


class FileTooLargeError(MediaFlowError):
    code = "file_too_large"
    status_code = status.HTTP_413_CONTENT_TOO_LARGE
    message = "The uploaded file is larger than the allowed maximum."


class UnsupportedInputFormatError(MediaFlowError):
    code = "unsupported_input_format"
    status_code = status.HTTP_415_UNSUPPORTED_MEDIA_TYPE
    message = "That input format is not supported."


class UnsupportedOutputFormatError(MediaFlowError):
    code = "unsupported_output_format"
    status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
    message = "That output format is not supported."


class UnsupportedConversionPairError(MediaFlowError):
    code = "unsupported_conversion_pair"
    status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
    message = "That conversion is not supported."


class InvalidMediaError(MediaFlowError):
    code = "invalid_media"
    status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
    message = "The file could not be read as media."


class ProbeFailedError(InvalidMediaError):
    code = "probe_failed"
    message = "The media could not be inspected."


class UnsafeArchiveError(MediaFlowError):
    code = "unsafe_archive"
    status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
    message = "This archive contains entries MediaFlow will not extract."


class ArchiveTooLargeError(MediaFlowError):
    code = "archive_too_large"
    status_code = status.HTTP_413_CONTENT_TOO_LARGE
    message = "This archive expands to more content than MediaFlow can convert."


class ConversionFailedError(MediaFlowError):
    code = "conversion_failed"
    status_code = status.HTTP_500_INTERNAL_SERVER_ERROR
    message = "The conversion failed."


class ConversionTimeoutError(MediaFlowError):
    code = "conversion_timeout"
    status_code = status.HTTP_504_GATEWAY_TIMEOUT
    message = "The conversion took too long and was stopped."


class JobNotFoundError(MediaFlowError):
    code = "job_not_found"
    status_code = status.HTTP_404_NOT_FOUND
    message = "That conversion does not exist."


class OutputNotReadyError(MediaFlowError):
    code = "output_not_ready"
    status_code = status.HTTP_409_CONFLICT
    message = "The conversion has not finished yet."


class ConversionExpiredError(MediaFlowError):
    code = "conversion_expired"
    status_code = status.HTTP_410_GONE
    message = "This conversion has expired and its files were deleted."


class SessionRequiredError(MediaFlowError):
    code = "session_required"
    status_code = status.HTTP_401_UNAUTHORIZED
    message = "No workspace session was found. Create a temporary workspace to start."


class SessionExpiredError(MediaFlowError):
    code = "session_expired"
    status_code = status.HTTP_401_UNAUTHORIZED
    message = "Your workspace session has expired."


class WorkspaceNotFoundError(MediaFlowError):
    code = "workspace_not_found"
    status_code = status.HTTP_404_NOT_FOUND
    message = "That workspace does not exist."


class WorkspaceExpiredError(MediaFlowError):
    code = "workspace_expired"
    status_code = status.HTTP_410_GONE
    message = "This workspace has expired and its files were deleted."


class FolderNotFoundError(MediaFlowError):
    code = "folder_not_found"
    status_code = status.HTTP_404_NOT_FOUND
    message = "That folder does not exist."


class MediaFileNotFoundError(MediaFlowError):
    code = "file_not_found"
    status_code = status.HTTP_404_NOT_FOUND
    message = "That file does not exist."


class InvalidFolderMoveError(MediaFlowError):
    code = "invalid_folder_move"
    status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
    message = "A folder cannot be moved into itself or one of its own subfolders."


class DuplicateFolderNameError(MediaFlowError):
    code = "duplicate_folder_name"
    status_code = status.HTTP_409_CONFLICT
    message = "A folder with that name already exists here."


class FolderNotEmptyError(MediaFlowError):
    code = "folder_not_empty"
    status_code = status.HTTP_409_CONFLICT
    message = "This folder is not empty. Confirm a recursive delete to remove its contents."


class FileHasOutputsError(MediaFlowError):
    code = "file_has_outputs"
    status_code = status.HTTP_409_CONFLICT
    message = "This file has converted outputs. Confirm a cascading delete to remove them too."


class TooManyFilesError(MediaFlowError):
    code = "too_many_files"
    status_code = status.HTTP_413_CONTENT_TOO_LARGE
    message = "That upload contains too many files."


class WorkspaceFileLimitError(MediaFlowError):
    code = "workspace_file_limit"
    status_code = status.HTTP_409_CONFLICT
    message = "This workspace already holds the maximum number of files."


class WorkspaceStorageLimitError(MediaFlowError):
    code = "workspace_storage_limit"
    status_code = status.HTTP_413_CONTENT_TOO_LARGE
    message = "This workspace has no room left for more files."


class ConversionConflictError(MediaFlowError):
    code = "conversion_conflict"
    status_code = status.HTTP_409_CONFLICT
    message = "That file already has a conversion running for this format."


class StoredFileMissingError(MediaFlowError):
    code = "stored_file_missing"
    status_code = status.HTTP_410_GONE
    message = "The stored file is no longer available."


class ArchiveFailedError(MediaFlowError):
    code = "archive_failed"
    status_code = status.HTTP_500_INTERNAL_SERVER_ERROR
    message = "The workspace archive could not be created."


class AuthenticationRequiredError(MediaFlowError):
    code = "authentication_required"
    status_code = status.HTTP_401_UNAUTHORIZED
    message = "Sign in to continue."


class AccountSessionExpiredError(AuthenticationRequiredError):
    code = "account_session_expired"
    message = "Your account session has expired. Sign in again."


class InvalidCredentialsError(MediaFlowError):
    code = "invalid_credentials"
    status_code = status.HTTP_401_UNAUTHORIZED
    message = "The email or password is incorrect."


class DuplicateAccountError(MediaFlowError):
    code = "duplicate_account"
    status_code = status.HTTP_409_CONFLICT
    message = "An account with that email already exists."


class CsrfRejectedError(MediaFlowError):
    code = "csrf_rejected"
    status_code = status.HTTP_403_FORBIDDEN
    message = "The request could not be verified. Refresh the page and try again."


class PersistentWorkspaceLimitError(MediaFlowError):
    code = "workspace_limit_exceeded"
    status_code = status.HTTP_409_CONFLICT
    message = "This account already has the maximum number of workspaces."


class InvalidWorkspaceClaimError(MediaFlowError):
    code = "invalid_workspace_claim"
    status_code = status.HTTP_409_CONFLICT
    message = "This temporary workspace cannot be saved to this account."


class WorkspaceAlreadyClaimedError(MediaFlowError):
    code = "workspace_already_claimed"
    status_code = status.HTTP_409_CONFLICT
    message = "This workspace has already been saved."


class AccountDeletionConfirmationError(MediaFlowError):
    code = "account_deletion_confirmation_failed"
    status_code = status.HTTP_403_FORBIDDEN
    message = "The password confirmation was incorrect."


class DirectUploadUnavailableError(MediaFlowError):
    code = "direct_upload_unavailable"
    status_code = status.HTTP_409_CONFLICT
    message = "Direct uploads are not available on this deployment."


class UploadNotFoundError(MediaFlowError):
    code = "upload_not_found"
    status_code = status.HTTP_404_NOT_FOUND
    message = "That upload does not exist."


class UploadExpiredError(MediaFlowError):
    code = "upload_expired"
    status_code = status.HTTP_410_GONE
    message = "This upload expired before it was finalized. Start it again."


class UploadAlreadyCompletedError(MediaFlowError):
    code = "upload_already_completed"
    status_code = status.HTTP_409_CONFLICT
    message = "This upload has already been finalized."


class UploadIncompleteError(MediaFlowError):
    code = "upload_incomplete"
    status_code = status.HTTP_409_CONFLICT
    message = "No uploaded object was found for this upload."


class UploadSizeMismatchError(MediaFlowError):
    code = "upload_size_mismatch"
    status_code = status.HTTP_409_CONFLICT
    message = "The uploaded object does not match the declared size."


class ScratchUnavailableError(MediaFlowError):
    code = "scratch_unavailable"
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    message = "The server has no room to process this file right now. Try again."


class StorageDeletionError(MediaFlowError):
    code = "storage_deletion_failed"
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    message = "Some stored files could not be deleted. Try again."
