local ReplicatedStorage = game:GetService("ReplicatedStorage")
local CloneRemote = ReplicatedStorage.Remotes.CloneAsset
local debounce = {}

CloneRemote.OnServerEvent:Connect(function(player, folderName)
	if type(folderName) ~= "string" then
		return
	end
	if debounce[player] then
		return
	end
	debounce[player] = true
	local folder = ReplicatedStorage[folderName]
	folder:Clone().Parent = workspace
	task.delay(2, function()
		debounce[player] = nil
	end)
end)
