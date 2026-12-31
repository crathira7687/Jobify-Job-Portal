class TreeNode:
    def __init__(self, val):
        self.val = val
        self.left = None
        self.right = None


def largest_leaf_value(root):

    
    if root is None:
        return None

    if root.left is None and root.right is None:
        return root.val

    left_max = largest_leaf_value(root.left)
    right_max = largest_leaf_value(root.right)

    
    if left_max is None:
        return right_max

    if right_max is None:
        return left_max

return max(left_max, right_max)

root = TreeNode(10)
root.left = TreeNode(8)
root.right = TreeNode(15)

root.left.right = TreeNode(12)
root.right.left = TreeNode(7)

print(largest_leaf_value(root))